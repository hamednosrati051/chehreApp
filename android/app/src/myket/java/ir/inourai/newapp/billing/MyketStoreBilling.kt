package ir.inourai.newapp.billing

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.util.Log
import ir.inourai.newapp.data.Session
import ir.myket.billingclient.IabHelper
import ir.myket.billingclient.util.IabResult
import ir.myket.billingclient.util.Inventory
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeout
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** v20: پیاده‌سازی Myket Billing Client SDK 2.3 برای فلِیور مایکت —
 *  جایگزین AIDL دستی (همان مسیری که در بازارِ پیش از v17 صفحه‌ی پرداخت
 *  را باز نمی‌کرد). فقط در فلِیور مایکت کامپایل می‌شود (SDK وابستگی
 *  myketImplementation است)؛ فلِیور بازار آن را نمی‌بیند.
 *  اتصال IabHelper یک‌بار برقرار و نگه داشته می‌شود؛ همه‌ی متدهای
 *  suspend پیش از کار، اتصال را تضمین می‌کنند.
 *
 *  وریفای امضای محلی SDK با کلید عمومی مایکت انجام می‌شود (IabHelper
 *  خودش امضا را چک می‌کند)؛ وریفای نهایی همچنان سروری است (کلید RSA در
 *  env بک‌اند) و همان مرجع نهایی است. verifyAndConsume /
 *  createPendingPurchase / recoverPurchases از کلاس پایه به ارث می‌رسند
 *  و بدون تغییر همان‌اند؛ فقط ترابری (اتصال، خرید، query، consume)
 *  عوض شده است. */
class MyketStoreBilling(
    marketPackage: String,
    bindAction: String,
) : StoreBilling(marketPackage, bindAction), PurchaseFlowBilling {
    @Volatile
    private var helper: IabHelper? = null
    private val setupMutex = Mutex()

    /** خطای SDK را به مرحله‌ی دقیق نگاشت می‌کند (برای پیام کاربر). */
    private fun mapError(context: Context, result: IabResult): BillingLaunchException {
        val stage = when (result.response) {
            IabHelper.BILLING_RESPONSE_RESULT_BILLING_UNAVAILABLE ->
                BillingLaunchStage.BILLING_UNSUPPORTED
            IabHelper.BILLING_RESPONSE_RESULT_ITEM_UNAVAILABLE,
            IabHelper.BILLING_RESPONSE_RESULT_DEVELOPER_ERROR,
            IabHelper.BILLING_RESPONSE_RESULT_ERROR,
            IabHelper.BILLING_RESPONSE_RESULT_ITEM_ALREADY_OWNED,
            IabHelper.BILLING_RESPONSE_RESULT_ITEM_NOT_OWNED ->
                BillingLaunchStage.BUY_INTENT_FAILED
            else -> BillingLaunchStage.BIND_FAILED
        }
        return billingFailure(context, stage, result.response)
    }

    /** اتصال IabHelper را برقرار می‌کند (اگر برقرار نیست) و آن را
     *  برمی‌گرداند؛ هر شکست BillingLaunchException است. */
    private suspend fun ensureConnected(context: Context): IabHelper {
        helper?.let { return it }
        return setupMutex.withLock {
            helper?.let { return@withLock it }
            val h = IabHelper(
                context.applicationContext,
                StoreConfig.MYKET_RSA_PUBLIC_KEY,
            )
            val result = try {
                withTimeout(BIND_TIMEOUT_MS) {
                    suspendCancellableCoroutine<IabResult> { cont ->
                        h.startSetup { r ->
                            if (cont.isActive) cont.resume(r)
                        }
                        cont.invokeOnCancellation {
                            try {
                                h.dispose()
                            } catch (_: Exception) {
                            }
                        }
                    }
                }
            } catch (e: TimeoutCancellationException) {
                try {
                    h.dispose()
                } catch (_: Exception) {
                }
                throw billingFailure(context, BillingLaunchStage.BIND_TIMEOUT)
            }
            if (!result.isSuccess) {
                try {
                    h.dispose()
                } catch (_: Exception) {
                }
                throw mapError(context, result)
            }
            helper = h
            h
        }
    }

    /** Activity را از Context بیرون می‌کشد (launchPurchaseFlow به
     *  Activity نیاز دارد؛ SDK در 2.3 خودش نتیجه را برمی‌گرداند و
     *  onActivityResult دستی لازم نیست). */
    private fun findActivity(context: Context): Activity? {
        var c: Context? = context
        while (c != null) {
            if (c is Activity) return c
            c = (c as? ContextWrapper)?.baseContext
        }
        return null
    }

    /** یک بار queryInventoryAsync مایکت (خریدهای مصرف‌نشده). */
    private suspend fun queryInventoryOnce(context: Context): Inventory {
        val h = ensureConnected(context)
        return suspendCancellableCoroutine { cont ->
            h.queryInventoryAsync(true, null) { result, inventory ->
                if (result.isSuccess && inventory != null) {
                    if (cont.isActive) cont.resume(inventory)
                } else {
                    if (cont.isActive) cont.resumeWithException(mapError(context, result))
                }
            }
        }
    }

    /** v24: موجودی استور (خریدهای مصرف‌نشده) با تلاش دوباره — طبق
     *  مستندات مایکت queryInventory همه‌ی خریدهای مصرف‌نشده را
     *  برمی‌گرداند و بازیابی بعد از بسته‌شدن/خطا باید همان‌ها را
     *  وریفای و consume کند؛ query ناموفق تا ۳ بار با مکث پلکانی
     *  (۱ و ۲ ثانیه) تکرار می‌شود و بعد خطا پرتاب می‌شود. */
    private suspend fun queryInventory(context: Context): Inventory {
        var lastFailure: Exception? = null
        for (attempt in 1..3) {
            try {
                return queryInventoryOnce(context)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                lastFailure = e
                Log.w(
                    "ChehreSazBilling",
                    "Myket queryInventory attempt $attempt/3 failed",
                    e,
                )
                if (attempt < 3) delay(attempt * 1000L)
            }
        }
        throw lastFailure ?: RuntimeException("Myket queryInventory failed")
    }

    /** خرید یک SKU از راه Myket SDK؛ برمی‌گرداند OwnedPurchase، یا null
     *  اگر کاربر پرداخت را لغو کرد. onFlowBegan نادیده گرفته می‌شود —
     *  SDK مایکت کالبکِ شروعِ جریان ندارد، پس برای مایکت هیچ ردیف
     *  pendingی از پیش ساخته نمی‌شود؛ وریفای سروری وقتی pendingId
     *  null است ردیف خرید را خودش می‌سازد. هر شکست دیگر
     *  BillingLaunchException است. */
    override suspend fun purchaseProduct(
        context: Context,
        sku: String,
        onFlowBegan: (() -> Unit)?,
        packId: Long?,
    ): OwnedPurchase? {
        val h = ensureConnected(context)
        val activity = findActivity(context)
            ?: throw billingFailure(context, BillingLaunchStage.BIND_FAILED)
        return suspendCancellableCoroutine { cont ->
            // v20: آرگومان چهارم همان payload است — شناسه‌ی کاربر
            // («user:<id>») تا خریدار قابل شناسایی باشد.
            h.launchPurchaseFlow(
                activity,
                sku,
                { result, purchase ->
                    if (result.isSuccess && purchase != null) {
                        val owned = OwnedPurchase(
                            purchaseToken = purchase.token,
                            sku = purchase.sku,
                            purchaseData = purchase.originalJson,
                            signature = purchase.signature,
                        )
                        // v19 (5): توکن همان لحظه‌ی موفقیت ذخیره می‌شود تا
                        // اگر اپ پیش از وریفای بسته شد، در resume بعدی
                        // دوباره وریفای شود. v20 (2): packId هم ذخیره
                        // می‌شود تا وریفایِ دوباره بدون packs() باشد.
                        persistUnverifiedPurchase(context, owned, packId = packId)
                        if (cont.isActive) cont.resume(owned)
                    } else if (result.response ==
                        IabHelper.BILLING_RESPONSE_RESULT_USER_CANCELED ||
                        result.response == IabHelper.IABHELPER_USER_CANCELLED
                    ) {
                        if (cont.isActive) cont.resume(null)
                    } else {
                        if (cont.isActive) {
                            cont.resumeWithException(mapError(context, result))
                        }
                    }
                },
                Session.developerPayload(),
            )
        }
    }

    /** خریدهای مصرف‌نشده‌ی استور (برای بازیابی خریدهای ناتمام).
     *  v23: مایکت وقتی کاربر هیچ خرید مصرف‌نشده‌ای ندارد، query
     *  موجودی را خطا می‌دهد (به‌جای فهرست خالی) و همین هر بار شروع
     *  اپ بنر «بازیابی خرید ناتمام ناموفق بود» می‌آورد. شکست این
     *  query در مسیر بازیابی یعنی «چیزی برای بازیابی نیست» —
     *  فهرست خالی برمی‌گردد و هیچ بنری نمی‌آید. خرید واقعی از این
     *  مسیر نمی‌گذرد (launchPurchaseFlow) و consume هم query خودش
     *  را دارد، پس این بلعیدن فقط مال بازیابی است.
     *  v24: پیش از این نتیجه، queryInventory سه بار با مکث تلاش
     *  می‌شود تا خطای گذرا خرید واقعی را گم نکند. */
    override suspend fun getOwnedPurchases(context: Context): List<OwnedPurchase> {
        return try {
            queryInventory(context).allPurchases.map {
                OwnedPurchase(
                    purchaseToken = it.token,
                    sku = it.sku,
                    purchaseData = it.originalJson,
                    signature = it.signature,
                )
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.w(
                "ChehreSazBilling",
                "Myket getOwnedPurchases: inventory query failed, " +
                    "treating as nothing to recover",
                e,
            )
            emptyList()
        }
    }

    /** مصرف خرید در استور بعد از وریفای موفق سرور. consumeAsync به
     *  خودِ Purchase نیاز دارد، پس اول از موجودی پیداش می‌کنیم. */
    override suspend fun consume(context: Context, purchaseToken: String) {
        val h = ensureConnected(context)
        val purchase = queryInventory(context).allPurchases
            .firstOrNull { it.token == purchaseToken }
            ?: throw RuntimeException("consume failed: token not in inventory")
        return suspendCancellableCoroutine { cont ->
            h.consumeAsync(purchase) { _, result ->
                if (result.isSuccess) {
                    if (cont.isActive) cont.resume(Unit)
                } else {
                    if (cont.isActive) {
                        cont.resumeWithException(
                            RuntimeException("consume failed: ${result.message}"),
                        )
                    }
                }
            }
        }
    }

    /** قطع اتصال Myket SDK (موقع destroy شدن اپ). */
    override fun disconnect() {
        try {
            helper?.dispose()
        } catch (_: Exception) {
        }
        helper = null
    }
}
