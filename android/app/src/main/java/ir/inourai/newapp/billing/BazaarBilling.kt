package ir.inourai.newapp.billing

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentSender
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.os.Parcel
import android.util.Log
import androidx.activity.ComponentActivity
import ir.cafebazaar.poolakey.Connection
import ir.cafebazaar.poolakey.Payment
import ir.cafebazaar.poolakey.config.PaymentConfiguration
import ir.cafebazaar.poolakey.config.SecurityCheck
import ir.cafebazaar.poolakey.exception.AbortedException
import ir.cafebazaar.poolakey.exception.BazaarNotFoundException
import ir.cafebazaar.poolakey.exception.BazaarNotSupportedException
import ir.cafebazaar.poolakey.exception.DisconnectException
import ir.cafebazaar.poolakey.exception.DynamicPriceNotSupportedException
import ir.cafebazaar.poolakey.exception.IAPNotSupportedException
import ir.cafebazaar.poolakey.exception.PurchaseHijackedException
import ir.cafebazaar.poolakey.exception.ResultNotOkayException
import ir.cafebazaar.poolakey.exception.SubsNotSupportedException
import ir.cafebazaar.poolakey.request.PurchaseRequest
import ir.inourai.newapp.data.Api
import ir.inourai.newapp.data.BalanceStore
import ir.inourai.newapp.data.CreatePendingPurchaseRequest
import ir.inourai.newapp.data.PurchaseVerifyRequest
import ir.inourai.newapp.data.Session
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeout
import org.json.JSONArray
import org.json.JSONObject
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/** پرداخت درون‌برنامه‌ای استور (v15 مایکت) — بازار یا مایکت، بر اساس فلِیور بیلد.
 *  هر دو استور همان اینترفیس AIDL گوگل‌پلی (IInAppBillingService) را آینه می‌کنند؛
 *  فقط پکیج استور + اکشن bind فرق می‌کند (از BuildConfig هر فلِیور می‌آید).
 *  هیچ کلید RSA در اپ نیست؛ وریفای خرید سروری است (کلید RSA در env بک‌اند).
 *  ورود با بازار + OTP دست نخورده و در هر دو فلِیور همان است.
 *
 *  چرخه‌ی خرید (پک‌ها consumable هستند):
 *  خرید از استور ← وریفای سروری (RSA + idempotency) ← consume در استور
 *  ← رفرش موجودی. خرید ناتمام (وریفای‌شده ولی consumeنشده، یا برعکس)
 *  موقع شروع اپ با recoverPurchases بازیابی می‌شود.
 *
 *  توجه: وریفای سروری امضای بازار و مایکت هر دو را می‌شناسد (مایکت فقط
 *  وقتی امضای بازار نامعتبر بود، امتحان می‌شود). خود bind و شروع خرید
 *  مایکت از همین حالا درست است.
 */
data class OwnedPurchase(
    val purchaseToken: String,
    val sku: String,
    val purchaseData: String,
    val signature: String,
)

/** مرحله‌ی شکستِ بازشدن پرداخت استور — برای پیام دقیق به کاربر و
 *  تشخیص علت (به‌جای پیام کلی «دوباره تلاش کن»). */
enum class BillingLaunchStage {
    BIND_FAILED, // bindService همان اول false داد (سرویس استور در دسترس نیست)
    BIND_TIMEOUT, // اتصال به سرویس استور بیش از ۱۵ ثانیه طول کشید
    BILLING_UNSUPPORTED, // isBillingSupported کد غیرصفر برگرداند
    BUY_INTENT_FAILED, // getBuyIntent کد غیرصفر برگرداند
    NO_BUY_INTENT, // getBuyIntent باندل یا BUY_INTENT نداشت
    NO_BINDER, // سرویس وصل شد ولی binder نداشت
    DISCONNECTED, // اتصال برقرار به استور وسط کار قطع شد (فقط Poolakey)
}

/** تشخیص‌های دستگاه/نصب که علت شکستِ بازشدن پرداخت را مشخص می‌کنند.
 *  مهم‌ترین‌شان installerPackage است: اگر نصب‌کننده‌ی همین اپ پکیج
 *  استور نباشد (مثلاً سایدلود از لینک مستقیم)، استور به آن پرداخت
 *  نمی‌دهد — حتی اگر اپ استور نصب باشد و ورود با آن کار کند. */
data class BillingDiagnostics(
    val storeId: String, // bazaar / myket (فلِیور همین بیلد)
    val marketPackage: String, // پکیج استور همین فلِیور
    val storeAppInstalled: Boolean, // اپ استور روی گوشی نصب است؟
    val storeAppVersion: String?, // نسخه‌ی اپ استور (اگر نصب است)
    val installerPackage: String?, // نصب‌کننده‌ی همین اپ؛ برابر marketPackage یعنی از استور نصب شده، null یا غیر آن یعنی سایدلود/نامشخص
    val isBillingSupportedCode: Int?,
    val buyIntentCode: Int?,
)

/** خطای typed بازشدن پرداخت: مرحله + کد استور + تشخیص‌ها. پیام
 *  exception خودش همه‌ی تشخیص‌ها را دارد تا در Logcat خوانا باشد. */
class BillingLaunchException(
    val stage: BillingLaunchStage,
    val code: Int? = null,
    val diagnostics: BillingDiagnostics,
    val storeName: String,
) : RuntimeException(
    "billing launch failed stage=$stage code=$code store=${diagnostics.storeId} " +
        "storeAppInstalled=${diagnostics.storeAppInstalled} " +
        "storeAppVersion=${diagnostics.storeAppVersion} " +
        "installer=${diagnostics.installerPackage} " +
        "isBillingSupported=${diagnostics.isBillingSupportedCode} " +
        "buyIntent=${diagnostics.buyIntentCode}",
)

private const val DESCRIPTOR = "com.android.vending.billing.IInAppBillingService"

/** معادل دستیِ Proxy تولیدشده توسط AIDL برای
 *  com.android.vending.billing.IInAppBillingService (بازار و مایکت هر دو
 *  IAB نسخه‌ی ۳ را آینه می‌کنند). کدهای تراکنش دقیقاً به ترتیب اعلان AIDL هستند و
 *  مارشال‌کردن Parcel هم همان الگوی تولیدشده است.
 *
 *  چرا دستی؟ کامپایل فایل Java تولیدشده‌ی AIDL به Gradle Worker Daemon
 *  نیاز دارد که در سندباکس این VM زنده نمی‌ماند؛ با Proxy دستی، پروژه
 *  کاملاً Kotlin می‌شود و آن مرحله حذف می‌شود.
 */
private class InAppBillingProxy(private val remote: IBinder) {
    private fun transact(code: Int, data: Parcel, reply: Parcel) {
        remote.transact(code, data, reply, 0)
        reply.readException()
    }

    private fun Parcel.writeBundleOrNull(bundle: Bundle?) {
        if (bundle != null) {
            writeInt(1)
            bundle.writeToParcel(this, 0)
        } else {
            writeInt(0)
        }
    }

    private fun Parcel.readBundleOrNull(): Bundle? {
        return if (readInt() != 0) Bundle.CREATOR.createFromParcel(this) else null
    }

    fun isBillingSupported(apiVersion: Int, packageName: String, type: String): Int {
        val data = Parcel.obtain()
        val reply = Parcel.obtain()
        try {
            data.writeInterfaceToken(DESCRIPTOR)
            data.writeInt(apiVersion)
            data.writeString(packageName)
            data.writeString(type)
            transact(1, data, reply)
            return reply.readInt()
        } finally {
            data.recycle()
            reply.recycle()
        }
    }

    fun getSkuDetails(
        apiVersion: Int,
        packageName: String,
        type: String,
        skusBundle: Bundle?,
    ): Bundle? {
        val data = Parcel.obtain()
        val reply = Parcel.obtain()
        try {
            data.writeInterfaceToken(DESCRIPTOR)
            data.writeInt(apiVersion)
            data.writeString(packageName)
            data.writeString(type)
            data.writeBundleOrNull(skusBundle)
            transact(2, data, reply)
            return reply.readBundleOrNull()
        } finally {
            data.recycle()
            reply.recycle()
        }
    }

    fun getBuyIntent(
        apiVersion: Int,
        packageName: String,
        sku: String,
        type: String,
        developerPayload: String,
    ): Bundle? {
        val data = Parcel.obtain()
        val reply = Parcel.obtain()
        try {
            data.writeInterfaceToken(DESCRIPTOR)
            data.writeInt(apiVersion)
            data.writeString(packageName)
            data.writeString(sku)
            data.writeString(type)
            data.writeString(developerPayload)
            transact(3, data, reply)
            return reply.readBundleOrNull()
        } finally {
            data.recycle()
            reply.recycle()
        }
    }

    fun getPurchases(
        apiVersion: Int,
        packageName: String,
        type: String,
        continuationToken: String?,
    ): Bundle? {
        val data = Parcel.obtain()
        val reply = Parcel.obtain()
        try {
            data.writeInterfaceToken(DESCRIPTOR)
            data.writeInt(apiVersion)
            data.writeString(packageName)
            data.writeString(type)
            data.writeString(continuationToken)
            transact(4, data, reply)
            return reply.readBundleOrNull()
        } finally {
            data.recycle()
            reply.recycle()
        }
    }

    fun consumePurchase(apiVersion: Int, packageName: String, purchaseToken: String): Int {
        val data = Parcel.obtain()
        val reply = Parcel.obtain()
        try {
            data.writeInterfaceToken(DESCRIPTOR)
            data.writeInt(apiVersion)
            data.writeString(packageName)
            data.writeString(purchaseToken)
            transact(5, data, reply)
            return reply.readInt()
        } finally {
            data.recycle()
            reply.recycle()
        }
    }

    fun getBuyIntentToReplaceSkus(
        apiVersion: Int,
        packageName: String,
        oldSkus: List<String>,
        newSku: String,
        type: String,
        developerPayload: String,
    ): Bundle? {
        val data = Parcel.obtain()
        val reply = Parcel.obtain()
        try {
            data.writeInterfaceToken(DESCRIPTOR)
            data.writeInt(apiVersion)
            data.writeString(packageName)
            data.writeStringList(oldSkus)
            data.writeString(newSku)
            data.writeString(type)
            data.writeString(developerPayload)
            transact(6, data, reply)
            return reply.readBundleOrNull()
        } finally {
            data.recycle()
            reply.recycle()
        }
    }

    fun getPurchaseHistory(
        apiVersion: Int,
        packageName: String,
        type: String,
        continuationToken: String?,
        extraParams: Bundle?,
    ): Bundle? {
        val data = Parcel.obtain()
        val reply = Parcel.obtain()
        try {
            data.writeInterfaceToken(DESCRIPTOR)
            data.writeInt(apiVersion)
            data.writeString(packageName)
            data.writeString(type)
            data.writeString(continuationToken)
            data.writeBundleOrNull(extraParams)
            transact(7, data, reply)
            return reply.readBundleOrNull()
        } finally {
            data.recycle()
            reply.recycle()
        }
    }
}

private const val API_VERSION = 3
private const val TYPE_INAPP = "inapp"

/** سقف انتظار برای اتصال به سرویس استور؛ بیشتر از این یعنی استور
 *  جواب نمی‌دهد و به‌جای سکوتِ بی‌پایان، خطای قابل‌نمایش برمی‌گردد.
 *  internal است تا پیاده‌سازی SDK مایکت (سورس‌ست فلِیور) هم از همان
 *  مقدار استفاده کند. */
internal const val BIND_TIMEOUT_MS = 15_000L

/** پرداخت یک استور (بازار یا مایکت) با همان AIDL خام؛ فقط پکیج استور
 *  و اکشن bind فرق می‌کند. پک‌ها از سرور می‌آیند (GET /coins/packs) و
 *  SKU مایکت همان مقدار bazaar_sku است — در ادمین چیزی اضافه نمی‌شود. */
open class StoreBilling(
    private val marketPackage: String,
    private val bindAction: String,
) {
    /** نام فارسی استور همین فلِیور برای پیام کاربر. */
    private val storeDisplayName: String
        get() = if (StoreConfig.STORE_ID == "myket") "مایکت" else "بازار"

    /** نصب‌کننده‌ی همین اپ: برابر پکیج استور یعنی از استور نصب شده؛
     *  null یا پکیج دیگر یعنی سایدلود/نامشخص. هرگز خطا نمی‌دهد. */
    private fun installerPackage(context: Context): String? {
        return try {
            val pm = context.packageManager
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                pm.getInstallSourceInfo(context.packageName).installingPackageName
            } else {
                @Suppress("DEPRECATION")
                pm.getInstallerPackageName(context.packageName)
            }
        } catch (_: Exception) {
            null
        }
    }

    /** تشخیص‌های دستگاه/نصب را جمع می‌کند؛ هرگز خطا نمی‌دهد (هر
     *  فیلد ناموفق null/false می‌شود تا خطای اصلی گم نشود). */
    private fun collectDiagnostics(
        context: Context,
        isBillingSupportedCode: Int? = null,
        buyIntentCode: Int? = null,
    ): BillingDiagnostics {
        var storeInstalled = false
        var storeVersion: String? = null
        try {
            val info = context.packageManager.getPackageInfo(marketPackage, 0)
            storeInstalled = true
            storeVersion = info.versionName
        } catch (_: Exception) {
            // اپ استور نصب نیست (یا دیده نمی‌شود) — همان هم یک تشخیص است.
        }
        return BillingDiagnostics(
            storeId = StoreConfig.STORE_ID,
            marketPackage = marketPackage,
            storeAppInstalled = storeInstalled,
            storeAppVersion = storeVersion,
            installerPackage = installerPackage(context),
            isBillingSupportedCode = isBillingSupportedCode,
            buyIntentCode = buyIntentCode,
        )
    }

    /** خطای typed بازشدن پرداخت را می‌سازد و کامل در Logcat می‌نویسد
     *  (تگ ChehreSazBilling) تا علت دقیق از روی گوشی خوانا باشد. */
    protected fun billingFailure(
        context: Context,
        stage: BillingLaunchStage,
        code: Int? = null,
        isBillingSupportedCode: Int? = null,
        buyIntentCode: Int? = null,
    ): BillingLaunchException {
        val ex = BillingLaunchException(
            stage = stage,
            code = code,
            diagnostics = collectDiagnostics(context, isBillingSupportedCode, buyIntentCode),
            storeName = storeDisplayName,
        )
        Log.e("ChehreSazBilling", "billing launch failed: $ex", ex)
        return ex
    }

    private suspend fun <T> withService(
        context: Context,
        block: (InAppBillingProxy) -> T,
    ): T {
        try {
            return withTimeout(BIND_TIMEOUT_MS) {
                suspendCancellableCoroutine { cont ->
                    val conn = object : ServiceConnection {
                        override fun onServiceConnected(name: ComponentName?, binder: IBinder?) {
                            try {
                                val service = binder?.let { InAppBillingProxy(it) }
                                    ?: throw billingFailure(context, BillingLaunchStage.NO_BINDER)
                                val result = block(service)
                                if (cont.isActive) cont.resume(result)
                            } catch (e: Exception) {
                                if (cont.isActive) cont.resumeWithException(e)
                            } finally {
                                try {
                                    context.unbindService(this)
                                } catch (_: Exception) {
                                }
                            }
                        }

                        override fun onServiceDisconnected(name: ComponentName?) {}
                    }
                    // اکشن bind مخصوص استور؛ اکشن گوگل‌پلی روی سرویس
                    // استور این گوشی جواب نمی‌دهد و bindService همان اول false می‌دهد.
                    val intent = Intent(bindAction)
                    intent.setPackage(marketPackage)
                    val bound = context.bindService(intent, conn, Context.BIND_AUTO_CREATE)
                    if (!bound) {
                        if (cont.isActive) {
                            cont.resumeWithException(
                                billingFailure(context, BillingLaunchStage.BIND_FAILED),
                            )
                        }
                    }
                    cont.invokeOnCancellation {
                        try {
                            context.unbindService(conn)
                        } catch (_: Exception) {
                        }
                    }
                }
            }
        } catch (e: TimeoutCancellationException) {
            throw billingFailure(context, BillingLaunchStage.BIND_TIMEOUT)
        }
    }

    /** ساخت Intent خرید برای یک SKU؛ لانچ آن با StartIntentSenderForResult است.
     *  پیش از getBuyIntent، isBillingSupported صدا زده می‌شود (جریان
     *  استاندارد IABv3؛ همان کاری که Poolakey موقع اتصال می‌کند) تا
     *  پشتیبانی‌نشدنِ پرداخت پیش از ساخت Intent مشخص شود و کد واقعی‌اش
     *  در خطا بیاید. هر شکست یک BillingLaunchException typed است.
     *  v19 (1): developerPayload شناسه‌ی کاربر ماست («user:<id>») تا
     *  خریدارِ پرداختِ گزارش‌نشده هم قابل شناسایی باشد. */
    suspend fun getBuyIntentSender(
        context: Context,
        sku: String,
        developerPayload: String = Session.developerPayload(),
    ): IntentSender {
        return withService(context) { service ->
            val supported = try {
                service.isBillingSupported(API_VERSION, context.packageName, TYPE_INAPP)
            } catch (e: Exception) {
                throw billingFailure(context, BillingLaunchStage.BILLING_UNSUPPORTED)
            }
            if (supported != 0) {
                throw billingFailure(
                    context,
                    BillingLaunchStage.BILLING_UNSUPPORTED,
                    supported,
                    isBillingSupportedCode = supported,
                )
            }
            val result = service.getBuyIntent(
                API_VERSION,
                context.packageName,
                sku,
                TYPE_INAPP,
                developerPayload,
            ) ?: throw billingFailure(context, BillingLaunchStage.NO_BUY_INTENT)
            val code = result.getInt("RESPONSE_CODE")
            if (code != 0) {
                throw billingFailure(
                    context,
                    BillingLaunchStage.BUY_INTENT_FAILED,
                    code,
                    isBillingSupportedCode = supported,
                    buyIntentCode = code,
                )
            }
            @Suppress("DEPRECATION")
            val pendingIntent = result.getParcelable<android.app.PendingIntent>("BUY_INTENT")
            pendingIntent?.intentSender
                ?: throw billingFailure(
                    context,
                    BillingLaunchStage.NO_BUY_INTENT,
                    buyIntentCode = code,
                )
        }
    }

    /** نتیجه‌ی Intent خرید را به خرید owned تبدیل می‌کند (یا null اگر لغو شده). */
    fun parsePurchaseResult(data: Intent?): OwnedPurchase? {
        if (data == null) return null
        if (data.getIntExtra("RESPONSE_CODE", 1) != 0) return null
        val purchaseData = data.getStringExtra("INAPP_PURCHASE_DATA") ?: return null
        val signature = data.getStringExtra("INAPP_DATA_SIGNATURE") ?: return null
        val json = JSONObject(purchaseData)
        return OwnedPurchase(
            purchaseToken = json.getString("purchaseToken"),
            sku = json.getString("productId"),
            purchaseData = purchaseData,
            signature = signature,
        )
    }

    /** خریدهای مصرف‌نشده‌ی استور (برای بازیابی خریدهای ناتمام). */
    open suspend fun getOwnedPurchases(context: Context): List<OwnedPurchase> {
        return withService(context) { service ->
            val out = mutableListOf<OwnedPurchase>()
            var continuation: String? = null
            do {
                val bundle = service.getPurchases(
                    API_VERSION,
                    context.packageName,
                    TYPE_INAPP,
                    continuation,
                ) ?: break
                if (bundle.getInt("RESPONSE_CODE") != 0) break
                val datas =
                    bundle.getStringArrayList("INAPP_PURCHASE_DATA_LIST") ?: arrayListOf()
                val sigs =
                    bundle.getStringArrayList("INAPP_DATA_SIGNATURE_LIST") ?: arrayListOf()
                for (i in datas.indices) {
                    val json = JSONObject(datas[i])
                    out.add(
                        OwnedPurchase(
                            purchaseToken = json.getString("purchaseToken"),
                            sku = json.getString("productId"),
                            purchaseData = datas[i],
                            signature = sigs.getOrNull(i) ?: "",
                        ),
                    )
                }
                continuation = bundle.getString("INAPP_CONTINUATION_TOKEN")
            } while (continuation != null)
            out
        }
    }

    /** مصرف خرید در استور بعد از وریفای موفق سرور. */
    open suspend fun consume(context: Context, purchaseToken: String) {
        withService(context) { service ->
            val code = service.consumePurchase(
                API_VERSION,
                context.packageName,
                purchaseToken,
            )
            if (code != 0) throw RuntimeException("consume failed: $code")
        }
    }

    /** قطع اتصال استور (موقع destroy شدن اپ)؛ پیاده‌سازی پایه هیچ‌کاری نمی‌کند. */
    open fun disconnect() {}

    /** وریفای سروری + consume؛ سرور idempotency را تضمین می‌کند
     *  (توکن تکراری دوباره شارژ نمی‌شود). برمی‌گرداند سکه‌ی هدیه‌ی
     *  اعطاشده در این خرید (v11؛ ۰ اگر هدیه‌ای نبود).
     *  v16: pendingId شناسه‌ی ردیف pending ساخته‌شده موقع tap-buy است؛
     *  null یعنی همان جریان قدیمی بدون pending (وریفای بدون تغییر).
     *  v19 (5): packId را فراخواننده می‌دهد (در PacksSheet.buy همان
     *  پکِ انتخاب‌شده است)؛ دیگر packs() صدا زده نمی‌شود تا یک
     *  قطعی شبکه همان‌جا وریفای را نکشد.
     *  v20 (2): packs() از اینجا کاملاً حذف شد — packId همیشه از
     *  فراخواننده می‌آید (خرید: همان پک انتخاب‌شده؛ بازیابی: نگاشت
     *  یک‌باره؛ وریفایِ دوباره: packId ذخیره‌شده با توکن). null یعنی
     *  ردیف قدیمیِ بدون packId؛ وریفایش با بازیابیِ owned انجام
     *  می‌شود، نه اینجا.
     *  بعد از consume موفق، توکنِ ذخیره‌شده‌ی همین خرید پاک می‌شود. */
    /** v24: وریفای‌ها سریال‌اند — خرید تازه، وریفایِ دوباره و
     *  بازیابیِ owned هم‌زمان روی یک توکن نمی‌افتند (consume دوم
     *  خطای الکی نمی‌دهد). وریفای سروری همچنان idempotent است. */
    private val verifyMutex = Mutex()

    suspend fun verifyAndConsume(
        context: Context,
        purchase: OwnedPurchase,
        packId: Long? = null,
        pendingId: Long? = null,
    ): Int = verifyMutex.withLock {
        val resolvedPackId = packId
            ?: throw IllegalArgumentException("verifyAndConsume requires packId")
        val resp = Api.service.verifyPurchase(
            PurchaseVerifyRequest(
                pack_id = resolvedPackId,
                purchase_token = purchase.purchaseToken,
                purchase_data = purchase.purchaseData,
                signature = purchase.signature,
                pending_id = pendingId,
            ),
        )
        // v21 (4): وریفای موفق یعنی خرید ثبت شد — موجودیِ جدید (مجموع،
        // نه دلتا) همین‌جا در حالتِ مشترک ثبت می‌شود تا عدد سکه دقیقاً
        // همین لحظه، در همه‌ی صفحه‌ها، درست شود؛ بدون ناوبری و بدون
        // تماس شبکه‌ی اضافه. فقط خرید موفق به اینجا می‌رسد: خطای
        // وریفای پیش از این خط پرتاب می‌شود و خریدِ لغوشده اصلاً وریفای
        // نمی‌شود. همه‌ی مسیرها (خرید، وریفایِ دوباره، بازیابی) از
        // همین‌جا می‌گذرند، پس هر سه همین رفتار را دارند.
        BalanceStore.updateCoins(resp.balance)
        consume(context, purchase.purchaseToken)
        // v24: فقط همین توکن از لیست ذخیره‌شده برداشته می‌شود؛
        // بقیه‌ی خریدهای در انتظار سر جایشان می‌مانند.
        removePersistedUnverifiedPurchase(context, purchase.purchaseToken)
        resp.gift_coins
    }

    /** v24: خریدهای وریفای‌نشده به‌صورت لیست در SharedPreferences
     *  نگه داشته می‌شوند (چند توکن هم‌زمان)، نه تک‌اسلات قبلی که
     *  خرید دوم اولی را گم می‌کرد. قالب: JSONArray از آبجکت‌های
     *  {purchase_token, sku, purchase_data, signature, pack_id,
     *  pending_id}. ردیف تک‌اسلات نسخه‌های قبل (کلیدهای جدا) در
     *  اولین خواندن به لیست مهاجرت می‌کند و چیزی از دست نمی‌رود. */
    private data class PersistedPurchase(
        val purchase: OwnedPurchase,
        val packId: Long?,
        val pendingId: Long?,
    )

    private fun pendingVerifyPrefs(context: Context) =
        context.getSharedPreferences("chehre_pending_verify", Context.MODE_PRIVATE)

    private fun savePersistedPurchases(context: Context, items: List<PersistedPurchase>) {
        val arr = JSONArray()
        for (item in items) {
            val obj = JSONObject()
                .put("purchase_token", item.purchase.purchaseToken)
                .put("sku", item.purchase.sku)
                .put("purchase_data", item.purchase.purchaseData)
                .put("signature", item.purchase.signature)
            if (item.packId != null) obj.put("pack_id", item.packId)
            if (item.pendingId != null) obj.put("pending_id", item.pendingId)
            arr.put(obj)
        }
        pendingVerifyPrefs(context).edit()
            .putString("unverified_purchases_json", arr.toString())
            // کلیدهای تک‌اسلات قدیمی بعد از مهاجرت/نوشتن لیست می‌روند
            // تا دوباره خوانده و تکراری نشوند.
            .remove("purchase_token").remove("sku").remove("purchase_data")
            .remove("signature").remove("pack_id").remove("pending_id")
            .apply()
    }

    private fun loadPersistedPurchases(context: Context): List<PersistedPurchase> {
        return try {
            val prefs = pendingVerifyPrefs(context)
            val json = prefs.getString("unverified_purchases_json", null)
            if (json != null) {
                val arr = JSONArray(json)
                val out = mutableListOf<PersistedPurchase>()
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    val token = obj.optString("purchase_token").takeIf { it.isNotBlank() }
                        ?: continue
                    val data = obj.optString("purchase_data").takeIf { it.isNotBlank() }
                        ?: continue
                    out += PersistedPurchase(
                        purchase = OwnedPurchase(
                            purchaseToken = token,
                            sku = obj.optString("sku"),
                            purchaseData = data,
                            signature = obj.optString("signature"),
                        ),
                        packId = obj.optLong("pack_id", -1L).takeIf { it >= 0 },
                        pendingId = obj.optLong("pending_id", -1L).takeIf { it >= 0 },
                    )
                }
                return out
            }
            // مهاجرت تک‌اسلات قدیمی (v19-v23) به لیست، بدون از دست رفتن.
            val token = prefs.getString("purchase_token", null) ?: return emptyList()
            val data = prefs.getString("purchase_data", null) ?: return emptyList()
            val migrated = listOf(
                PersistedPurchase(
                    purchase = OwnedPurchase(
                        purchaseToken = token,
                        sku = prefs.getString("sku", "") ?: "",
                        purchaseData = data,
                        signature = prefs.getString("signature", "") ?: "",
                    ),
                    // ردیف‌های پیش از v20 شناسه‌ی پک و پیش از v21 شناسه‌ی pending ندارند.
                    packId = prefs.getLong("pack_id", -1L).takeIf { it >= 0 },
                    pendingId = prefs.getLong("pending_id", -1L).takeIf { it >= 0 },
                ),
            )
            savePersistedPurchases(context, migrated)
            migrated
        } catch (_: Exception) {
            emptyList()
        }
    }

    /** v19 (5): توکن خریدِ وریفای‌نشده همان لحظه‌ی موفقیت خرید
     *  ذخیره می‌شود تا اگر اپ پیش از وریفای بسته/کشته شد، بعداً
     *  دوباره وریفای شود. v24: به لیست اضافه می‌شود (همان توکن
     *  دوباره ذخیره شود، ردیفش به‌روز می‌شود نه تکراری)؛ packId و
     *  pendingId هم با توکن می‌مانند تا وریفایِ دوباره بدون packs()
     *  و با همان ردیف pending انجام شود. وریفای سروری idempotent
     *  است، پس تلاشِ دوباره بی‌خطر است. */
    fun persistUnverifiedPurchase(
        context: Context,
        purchase: OwnedPurchase,
        packId: Long? = null,
        pendingId: Long? = null,
    ) {
        try {
            val existing = loadPersistedPurchases(context)
            val items = existing
                .filter { it.purchase.purchaseToken != purchase.purchaseToken }
                .toMutableList()
            // packId/pendingId خالی یعنی مقدار ذخیره‌شده‌ی قبلی همان
            // توکن حفظ شود (persist درونی SDK pending را نمی‌شناسد).
            val previous = existing
                .firstOrNull { it.purchase.purchaseToken == purchase.purchaseToken }
            items += PersistedPurchase(
                purchase = purchase,
                packId = packId ?: previous?.packId,
                pendingId = pendingId ?: previous?.pendingId,
            )
            savePersistedPurchases(context, items)
        } catch (_: Exception) {
        }
    }

    /** v24: فقط یک توکن از لیست برداشته می‌شود (بعد از وریفای+consume موفق همان خرید). */
    fun removePersistedUnverifiedPurchase(context: Context, purchaseToken: String) {
        try {
            val items = loadPersistedPurchases(context)
                .filter { it.purchase.purchaseToken != purchaseToken }
            savePersistedPurchases(context, items)
        } catch (_: Exception) {
        }
    }

    fun clearPersistedUnverifiedPurchase(context: Context) {
        try {
            pendingVerifyPrefs(context).edit().clear().apply()
        } catch (_: Exception) {
        }
    }

    /** v19 (5): وریفایِ دوباره‌ی توکن‌های ذخیره‌شده؛ true یعنی
     *  دست‌کم یکی موفق شد. v24: روی همه‌ی لیست تلاش می‌شود؛ شکست
     *  هر کدام بعد از تلاش روی بقیه پرتاب می‌شود تا فراخواننده در
     *  رزوم/بازکردن بعدی دوباره تلاش کند (توکن‌های ناموفق پاک
     *  نمی‌شوند). ردیف قدیمیِ بدون packId این‌جا وریفای نمی‌شود؛
     *  بازیابیِ owned آن را وریفای می‌کند. */
    suspend fun retryPendingVerify(context: Context): Boolean {
        val items = loadPersistedPurchases(context)
        if (items.isEmpty()) return false
        var recovered = 0
        var firstFailure: Exception? = null
        for ((purchase, packId, pendingId) in items) {
            if (packId == null) {
                Log.w(
                    "ChehreSazBilling",
                    "retryPendingVerify: persisted purchase has no packId (pre-v20 row); " +
                        "leaving it for owned-purchase recovery",
                )
                continue
            }
            try {
                verifyAndConsume(context, purchase, packId = packId, pendingId = pendingId)
                recovered++
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (firstFailure == null) firstFailure = e
                Log.e("ChehreSazBilling", "retryPendingVerify failed for sku=${purchase.sku}", e)
            }
        }
        if (firstFailure != null) throw firstFailure
        return recovered > 0
    }

    /** v16: ساخت ردیف pending روی سرور پیش از بازشدن پرداخت استور.
     *  شناسه را برمی‌گرداند؛ هر خطایی (شبکه، سرور) null می‌دهد تا خرید
     *  هرگز روی این تماس مسدود نشود — خریدار به جریان قدیمی می‌افتد. */
    suspend fun createPendingPurchase(packId: Long): Long? {
        return try {
            Api.service.createPendingPurchase(CreatePendingPurchaseRequest(pack_id = packId)).id
        } catch (e: Exception) {
            Log.w("ChehreSazBilling", "createPendingPurchase failed (falling back to legacy flow)", e)
            null
        }
    }

    /** بازیابی خریدهای ناتمام: همه‌ی ownedها وریفای و consume می‌شوند.
     *  تعداد بازیابی‌شده را برمی‌گرداند تا پیام دکمه دروغ نگوید.
     *  v16: شکست دیگر بی‌صدا بلعیده نمی‌شود — هر شکست لاگ می‌شود و
     *  اگر دست‌کم یکی شکست بخورد، بعد از تلاش روی همه، خطا پرتاب
     *  می‌شود تا فراخواننده آن را به کاربر نشان دهد.
     *  v20 (1): اول موجودی خوانده می‌شود؛ اگر خواندنش شکست خورد
     *  (مایکت وقتی خریدِ مصرف‌نشده‌ای نیست query را خطا می‌دهد) یا
     *  خالی بود، «چیزی برای بازیابی نیست» است — بدون خطا و بدون بنر.
     *  packs() فقط وقتی خوانده می‌شود که واقعاً خریدی برای وریفای هست. */
    suspend fun recoverPurchases(context: Context): Int {
        var recovered = 0
        var firstFailure: Exception? = null
        var failures = 0
        // v20 (1): موجودی اول؛ شکستِ query یعنی «چیزی برای بازیابی نیست».
        // v24: query خریدهای مصرف‌نشده تا ۳ بار با مکث پلکانی تلاش
        // می‌شود (بازار: getPurchasedProducts پولاکی؛ مایکت:
        // queryInventory داخل MyketStoreBilling خودش همین تلاش را
        // دارد و در نهایت فهرست خالی می‌دهد، پس این‌جا دوباره
        // تلاش نمی‌شود).
        var owned: List<OwnedPurchase>? = null
        var queryFailure: Exception? = null
        for (attempt in 1..3) {
            try {
                owned = getOwnedPurchases(context)
                queryFailure = null
                break
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                queryFailure = e
                Log.w(
                    "ChehreSazBilling",
                    "recoverPurchases: inventory query attempt $attempt/3 failed",
                    e,
                )
                if (attempt < 3) delay(attempt * 1000L)
            }
        }
        if (owned == null) {
            Log.w(
                "ChehreSazBilling",
                "recoverPurchases: inventory query failed after retries, " +
                    "treating as nothing to recover",
                queryFailure,
            )
            return 0
        }
        if (owned.isEmpty()) return 0
        // v19 (5): نگاشت sku→pack یک‌بار برای کل بازیابی خوانده می‌شود
        // (نه به‌ازای هر خرید)؛ وریفای هر خرید دیگر packs() نمی‌زند.
        val packIdsBySku = try {
            Api.service.packs().associate { it.bazaar_sku to it.id }
        } catch (e: Exception) {
            throw RuntimeException("بازیابی خرید ناتمام ناموفق بود؛ دوباره تلاش کن", e)
        }
        for (purchase in owned) {
            try {
                val packId = packIdsBySku[purchase.sku]
                    ?: throw RuntimeException("unknown sku: ${purchase.sku}")
                // v24: اگر همین توکن در لیست ذخیره‌شده هست، ردیف
                // pending خودش وصل می‌شود.
                val pendingId = loadPersistedPurchases(context)
                    .firstOrNull { it.purchase.purchaseToken == purchase.purchaseToken }
                    ?.pendingId
                verifyAndConsume(context, purchase, packId = packId, pendingId = pendingId)
                recovered++
            } catch (e: Exception) {
                failures++
                if (firstFailure == null) firstFailure = e
                Log.e("ChehreSazBilling", "recoverPurchases failed for sku=${purchase.sku}", e)
            }
        }
        if (firstFailure != null) {
            throw RuntimeException(
                "بازیابی $failures خرید ناتمام ناموفق بود؛ دوباره تلاش کن",
                firstFailure,
            )
        }
        return recovered
    }
}

/** v17: پیاده‌سازی Poolakey برای فلِیور بازار — جایگزین AIDL دستی.
 *  فقط وقتی STORE_ID == "bazaar" استفاده می‌شود؛ مایکت همان StoreBilling
 *  (AIDL دستی) را دارد. اتصال Poolakey یک‌بار برقرار و نگه داشته می‌شود؛
 *  همه‌ی متدهای suspend پیش از کار، اتصال را تضمین می‌کنند.
 *
 *  بررسی امضای محلی (SecurityCheck) خاموش است — هیچ کلید RSA در اپ نیست؛
 *  وریفای خرید فقط سروری است (کلید RSA در env بک‌اند) و همان مرجع نهایی است.
 *  verifyAndConsume / createPendingPurchase / recoverPurchases از کلاس
 *  پایه به ارث می‌رسند و بدون تغییر همان‌اند؛ فقط ترابری (اتصال، خرید،
 *  query، consume) عوض شده است. */
class PoolakeyStoreBilling(
    marketPackage: String,
    bindAction: String,
) : StoreBilling(marketPackage, bindAction), PurchaseFlowBilling {
    @Volatile
    private var payment: Payment? = null

    @Volatile
    private var connection: Connection? = null
    private val connectMutex = Mutex()

    /** خطای Poolakey را به مرحله‌ی دقیق نگاشت می‌کند (برای پیام کاربر). */
    private fun mapPoolakeyError(context: Context, t: Throwable): BillingLaunchException {
        val stage = when (t) {
            is BazaarNotFoundException -> BillingLaunchStage.BIND_FAILED
            is BazaarNotSupportedException -> BillingLaunchStage.BILLING_UNSUPPORTED
            is IAPNotSupportedException -> BillingLaunchStage.BILLING_UNSUPPORTED
            is SubsNotSupportedException -> BillingLaunchStage.BILLING_UNSUPPORTED
            is DisconnectException -> BillingLaunchStage.DISCONNECTED
            is ResultNotOkayException -> BillingLaunchStage.BUY_INTENT_FAILED
            is PurchaseHijackedException -> BillingLaunchStage.BUY_INTENT_FAILED
            is DynamicPriceNotSupportedException -> BillingLaunchStage.BUY_INTENT_FAILED
            is AbortedException -> BillingLaunchStage.BUY_INTENT_FAILED
            else -> BillingLaunchStage.BUY_INTENT_FAILED
        }
        val code = if (t is IAPNotSupportedException) 3 else null
        return billingFailure(context, stage, code)
    }

    /** اتصال Poolakey را برقرار می‌کند (اگر برقرار نیست) و Payment را
     *  برمی‌گرداند؛ هر شکست BillingLaunchException است. */
    private suspend fun ensureConnected(context: Context): Payment {
        payment?.let { return it }
        return connectMutex.withLock {
            payment?.let { return@withLock it }
            val pay = Payment(
                context.applicationContext,
                PaymentConfiguration(SecurityCheck.Disable, false),
            )
            val conn = try {
                withTimeout(BIND_TIMEOUT_MS) {
                    // نوع را صریح می‌دهیم تا استنتاج T از resume گیر نکند.
                    suspendCancellableCoroutine<Connection> { cont ->
                        val c = pay.connect {
                            connectionSucceed {
                                if (cont.isActive) cont.resume(this)
                            }
                            connectionFailed { t ->
                                if (cont.isActive) {
                                    cont.resumeWithException(mapPoolakeyError(context, t))
                                }
                            }
                            disconnected {
                                payment = null
                                connection = null
                            }
                        }
                        cont.invokeOnCancellation {
                            try {
                                c.disconnect()
                            } catch (_: Exception) {
                            }
                        }
                    }
                }
            } catch (e: TimeoutCancellationException) {
                throw billingFailure(context, BillingLaunchStage.BIND_TIMEOUT)
            }
            connection = conn
            payment = pay
            pay
        }
    }

    /** خرید یک SKU از راه Poolakey؛ برمی‌گرداند OwnedPurchase، یا null اگر
     *  کاربر پرداخت را لغو کرد. onFlowBegan وقتی صدا زده می‌شود که صفحه‌ی
     *  پرداخت بازار دارد باز می‌شود (همان‌جا ردیف pending ساخته می‌شود — B2).
     *  هر شکست دیگر BillingLaunchException است. */
    override suspend fun purchaseProduct(
        context: Context,
        sku: String,
        onFlowBegan: (() -> Unit)?,
        packId: Long?,
    ): OwnedPurchase? {
        val pay = ensureConnected(context)
        val registry = (context as? ComponentActivity)?.activityResultRegistry
            ?: throw billingFailure(context, BillingLaunchStage.BIND_FAILED)
        return suspendCancellableCoroutine { cont ->
            // توجه: کالبک‌های Poolakey همه به‌صورت receiver می‌آیند
            // (نه پارامتر)؛ `this` همان PurchaseCallback است.
            // v19 (1): آرگومان دوم PurchaseRequest همان payload است —
            // شناسه‌ی کاربر («user:<id>») تا خریدار قابل شناسایی باشد.
            pay.purchaseProduct(registry, PurchaseRequest(sku, Session.developerPayload(), "")) {
                purchaseFlowBegan { onFlowBegan?.invoke() }
                purchaseSucceed { info ->
                    // v19 (5): توکن همان لحظه‌ی موفقیت ذخیره می‌شود تا
                    // اگر اپ پیش از وریفای بسته شد، در resume بعدی
                    // دوباره وریفای شود. v20 (2): packId هم ذخیره
                    // می‌شود تا وریفایِ دوباره بدون packs() باشد.
                    persistUnverifiedPurchase(
                        context,
                        OwnedPurchase(
                            purchaseToken = info.purchaseToken,
                            sku = info.productId,
                            purchaseData = info.originalJson,
                            signature = info.dataSignature,
                        ),
                        packId = packId,
                    )
                    if (cont.isActive) {
                        cont.resume(
                            OwnedPurchase(
                                purchaseToken = info.purchaseToken,
                                sku = info.productId,
                                purchaseData = info.originalJson,
                                signature = info.dataSignature,
                            ),
                        )
                    }
                }
                purchaseCanceled {
                    if (cont.isActive) cont.resume(null)
                }
                purchaseFailed { t ->
                    if (cont.isActive) cont.resumeWithException(mapPoolakeyError(context, t))
                }
                failedToBeginFlow { t ->
                    if (cont.isActive) cont.resumeWithException(mapPoolakeyError(context, t))
                }
            }
        }
    }

    /** خریدهای مصرف‌نشده‌ی استور (برای بازیابی خریدهای ناتمام). */
    override suspend fun getOwnedPurchases(context: Context): List<OwnedPurchase> {
        val pay = ensureConnected(context)
        return suspendCancellableCoroutine { cont ->
            pay.getPurchasedProducts {
                querySucceed { list ->
                    if (cont.isActive) {
                        cont.resume(
                            list.map {
                                OwnedPurchase(
                                    purchaseToken = it.purchaseToken,
                                    sku = it.productId,
                                    purchaseData = it.originalJson,
                                    signature = it.dataSignature,
                                )
                            },
                        )
                    }
                }
                queryFailed { t ->
                    if (cont.isActive) cont.resumeWithException(mapPoolakeyError(context, t))
                }
            }
        }
    }

    /** مصرف خرید در استور بعد از وریفای موفق سرور. */
    override suspend fun consume(context: Context, purchaseToken: String) {
        val pay = ensureConnected(context)
        return suspendCancellableCoroutine { cont ->
            // توجه: consumeProduct برخلاف بقیه‌ی متدهای Poolakey، کالبک را
            // به‌صورت receiver می‌گیرد (نه پارامتر)؛ پس `this` همان
            // ConsumeCallback است و پارامتر صریح نمی‌گیرد.
            pay.consumeProduct(purchaseToken) {
                consumeSucceed {
                    if (cont.isActive) cont.resume(Unit)
                }
                consumeFailed { t ->
                    if (cont.isActive) {
                        cont.resumeWithException(RuntimeException("consume failed: ${t.message}"))
                    }
                }
            }
        }
    }

    /** قطع اتصال Poolakey (موقع destroy شدن اپ). */
    override fun disconnect() {
        try {
            connection?.disconnect()
        } catch (_: Exception) {
        }
        connection = null
        payment = null
    }
}

/** خرید با SDK استور (Poolakey برای بازار، Myket Billing Client SDK
 *  برای مایکت)؛ null یعنی کاربر لغو کرد. onFlowBegan فقط وقتی صدا زده
 *  می‌شود که SDK بگوید صفحه‌ی پرداخت دارد باز می‌شود — مایکت چنین
 *  کالبکی ندارد و آن را نادیده می‌گیرد (پس برای مایکت هیچ pendingی
 *  از پیش ساخته نمی‌شود). */
interface PurchaseFlowBilling {
    suspend fun purchaseProduct(
        context: Context,
        sku: String,
        onFlowBegan: (() -> Unit)? = null,
        // v20 (2): پکِ در حال خرید — با توکن ذخیره می‌شود تا وریفایِ
        // دوباره بدون packs() انجام شود.
        packId: Long? = null,
    ): OwnedPurchase?
}

/** نقطه‌ی ورود پرداخت برای همین بیلد: فلِیور بازار → Poolakey (ساخت
 *  مستقیم، دقیقاً مثل قبل)، فلِیور مایکت → Myket Billing Client SDK
 *  2.3. بقیه‌ی جریان (وریفای سروری، pending، بازیابی) یکی است. */
object Billing {
    private val delegate: StoreBilling =
        if (StoreConfig.STORE_ID == "bazaar") {
            PoolakeyStoreBilling(StoreConfig.MARKET_PACKAGE, StoreConfig.BILLING_BIND_ACTION)
        } else {
            // فلِیور مایکت: MyketStoreBilling در سورس‌ست مایکت زندگی
            // می‌کند و SDK مایکت را (که فقط همان فلِیور لینک می‌کند)
            // صدا می‌زند، پس سورس‌ست main نمی‌تواند مستقیم به آن ارجاع
            // دهد — با reflection ساخته می‌شود (minify خاموش است، پس
            // کلاس حذف نمی‌شود).
            val cls = Class.forName("ir.inourai.newapp.billing.MyketStoreBilling")
            val ctor = cls.getConstructor(String::class.java, String::class.java)
            ctor.newInstance(
                StoreConfig.MARKET_PACKAGE,
                StoreConfig.BILLING_BIND_ACTION,
            ) as StoreBilling
        }

    /** true یعنی همین فلِیور با Poolakey می‌خرد (بازار)؛ مایکت با SDK
     *  رسمی مایکت می‌خرد. */
    val isPoolakey: Boolean get() = delegate is PoolakeyStoreBilling

    suspend fun getBuyIntentSender(
        context: Context,
        sku: String,
        developerPayload: String = Session.developerPayload(),
    ): IntentSender =
        delegate.getBuyIntentSender(context, sku, developerPayload)

    fun parsePurchaseResult(data: Intent?): OwnedPurchase? =
        delegate.parsePurchaseResult(data)

    /** v19 (5): ذخیره‌ی توکنِ وریفای‌نشده (هر دو SDK موقع موفقیتِ خرید
     *  صدایش می‌زنند) + وریفایِ دوباره‌اش در resume بعدی.
     *  v21 (3): pendingId هم با توکن ذخیره می‌شود (پیش‌فرض null یعنی
     *  همان رفتار قدیمی؛ مایکت ردیف pending نمی‌سازد). */
    fun persistUnverifiedPurchase(
        context: Context,
        purchase: OwnedPurchase,
        packId: Long? = null,
        pendingId: Long? = null,
    ) = delegate.persistUnverifiedPurchase(context, purchase, packId, pendingId)

    suspend fun retryPendingVerify(context: Context): Boolean =
        delegate.retryPendingVerify(context)

    suspend fun getOwnedPurchases(context: Context): List<OwnedPurchase> =
        delegate.getOwnedPurchases(context)

    suspend fun consume(context: Context, purchaseToken: String) =
        delegate.consume(context, purchaseToken)

    suspend fun verifyAndConsume(
        context: Context,
        purchase: OwnedPurchase,
        packId: Long? = null,
        pendingId: Long? = null,
    ): Int = delegate.verifyAndConsume(context, purchase, packId, pendingId)

    suspend fun createPendingPurchase(packId: Long): Long? =
        delegate.createPendingPurchase(packId)

    suspend fun recoverPurchases(context: Context): Int =
        delegate.recoverPurchases(context)

    /** خرید با SDK استور (Poolakey برای بازار، Myket SDK برای مایکت)؛
     *  null یعنی کاربر لغو کرد. onFlowBegan وقتی صدا زده می‌شود که
     *  صفحه‌ی پرداخت دارد باز می‌شود (فقط Poolakey چنین کالبکی دارد).
     *  v20 (2): packId با توکن ذخیره می‌شود تا وریفایِ دوباره بدون
     *  packs() باشد. */
    suspend fun purchaseProduct(
        context: Context,
        sku: String,
        onFlowBegan: (() -> Unit)? = null,
        packId: Long? = null,
    ): OwnedPurchase? {
        val flow = delegate as? PurchaseFlowBilling
            ?: throw IllegalStateException("purchaseProduct is not supported for this store")
        return flow.purchaseProduct(context, sku, onFlowBegan, packId)
    }

    /** قطع اتصال استور (موقع destroy شدن اپ)؛ برای AIDL دستی هیچ‌کاری
     *  نمی‌کند (مسیر AIDL دیگر هیچ فلِیوری را سرو نمی‌کند — بازار
     *  Poolakey دارد، مایکت Myket SDK؛ کد AIDL فقط برای سازگاری مانده). */
    fun disconnect() = delegate.disconnect()
}
