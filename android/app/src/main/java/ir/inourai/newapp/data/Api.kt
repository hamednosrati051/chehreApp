package ir.inourai.newapp.data

import com.google.gson.GsonBuilder
import com.google.gson.JsonDeserializationContext
import com.google.gson.JsonDeserializer
import com.google.gson.JsonElement
import ir.inourai.newapp.billing.StoreConfig
import ir.inourai.newapp.data.Session.token
import java.lang.reflect.Type
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit
import org.json.JSONObject
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Path

// TODO: با آدرس واقعی بک‌اند خود اپ عوض شود.
private const val BASE_URL = "https://chehre.inourai.ir/api/v1/"

/** v25: کد نسخه‌ی همین بیلد — هر جا app_version_code به سرور
 *  فرستاده می‌شود (ورود و ثبت توکن دستگاه) از همین ثابت می‌آید تا
 *  با versionCode گریدل (۲۵) یکی بماند. */
const val APP_VERSION_CODE = 25

/** مهلت نوشتن/خواندن آپلود عکس (ثانیه) — دستور حامد: دو دقیقه. */
internal const val UPLOAD_TIMEOUT_SECONDS = 120L

data class OtpRequest(val mobile: String, val store: String? = null)
// v16: store اختیاری است (bazaar/myket)؛ نبودنش یعنی رفتار قدیمی.
// v24: ورود (OTP و بازار) نسخه‌ی اپ را هم می‌فرستد.
data class OtpVerify(
    val mobile: String,
    val code: String,
    val store: String? = null,
    val app_version_code: Int = APP_VERSION_CODE,
)
// v24: پاکت هدیه‌ی ورود — eligible یعنی این کاربر پاکت دارد، claimed
// یعنی گرفته شده، enabled یعنی از تنظیمات فعال است؛ سکه فقط با claim
// (ضربه‌ی کاربر) داده می‌شود، نه خودکار موقع ورود.
data class WelcomePacket(
    val eligible: Boolean = false,
    val claimed: Boolean = false,
    val enabled: Boolean = false,
    val coins: Int = 0,
    val text: String? = null,
)
data class TokenResponse(
    val token: String,
    val is_new: Boolean? = null,
    // v24: توکن تازه‌سازی + وضعیت پاکت هدیه + روشن‌بودن عکس هدیه‌ی ورود.
    val refresh_token: String? = null,
    val welcome_packet: WelcomePacket? = null,
    val entry_gift_enabled: Boolean? = null,
)
// v24: تازه‌سازی نشست — POST auth/refresh.
data class RefreshRequest(val refresh_token: String)
data class RefreshResponse(val token: String, val refresh_token: String? = null)
// v24: گرفتن پاکت هدیه — POST me/welcome-packet/claim. balance ممکن
// است عدد سکه باشد یا آبجکت موجودی؛ هر دو خوانده می‌شوند.
data class WelcomePacketClaimResponse(
    val balance: JsonElement? = null,
    val coins: Int = 0,
) {
    val balanceCoins: Int? get() = balanceCoinsOf(balance)
}

/** موجودی سکه از فیلد balance پاسخ سرور: عدد مستقیم یا آبجکت {coins}. */
fun balanceCoinsOf(balance: JsonElement?): Int? {
    if (balance == null || balance.isJsonNull) return null
    return try {
        when {
            balance.isJsonPrimitive -> balance.asInt
            balance.isJsonObject -> balance.asJsonObject.get("coins")?.asInt
            else -> null
        }
    } catch (_: Exception) {
        null
    }
}
// v13: Bazaar native login — server creates/links a user by Bazaar accountId.
data class BazaarLoginRequest(
    val account_id: String,
    val store: String? = null,
    val app_version_code: Int = APP_VERSION_CODE,
)
data class BazaarLinkRequest(val account_id: String, val store: String? = null)
data class BazaarLinkResponse(val ok: Boolean)
data class AppConfig(
    val min_app_version_code: Int = 0,
    val min_app_version_code_myket: Int = 0,
    val custom_prompt_coins: Int = 10,
    // v25: چندعکسی دنیاها/عکس سفارشی؛ نبودن فیلد یعنی روشن.
    val world_multi_photo_enabled: Boolean = true,
    val custom_multi_photo_enabled: Boolean = true,
)
// v24: auth/me موجودی، اعتبار عکس رایگان و وضعیت پاکت هدیه را هم
// می‌دهد؛ فیلدهای جدید nullable‌اند تا پاسخ قدیمی هم پارس شود.
data class MeResponse(
    val mobile_masked: String,
    val balance: JsonElement? = null,
    val free_image_credits: Int? = null,
    val welcome_packet: WelcomePacket? = null,
) {
    val balanceCoins: Int? get() = balanceCoinsOf(balance)
}
data class FavoriteRequest(val world_id: Long)
// v23: icon_url آیکون دسته از ادمین (افزایشی)؛ null/نبودن یعنی آیکون
// داخلی خود اپ نشان داده می‌شود و پاسخ قدیمی هم پارس می‌شود.
data class Category(
    val id: Long,
    val name: String,
    val slug: String,
    val icon_url: String? = null,
)
data class World(
    val id: Long,
    val name: String,
    val slug: String,
    val category_id: Long?,
    val sample_image_url: String?,
    val coin_price: Int,
    val is_featured: Boolean,
    val is_instagram_trend: Boolean = false,
    val is_iranian_trend: Boolean = false,
    val is_sport_trend: Boolean = false,
    val is_seasonal_trend: Boolean = false,
    // دخالت ادمین در «تازه‌های هفته» (نسخه‌ی ۱۰، افزایشی): نبودن
    // فیلد در JSON یعنی خودکار؛ اپ‌های قدیمی این دو را نمی‌شناسند.
    val is_fresh_pinned: Boolean = false,
    val is_fresh_hidden: Boolean = false,
    val created_at: String? = null,
)
data class Trend(
    val id: Long,
    val name: String,
    val key: String?,
    val sort_order: Int,
    val display_type: String,
    // nullable دفاعی: اگر بک‌اند برای ترندی world_ids نفرستد، خالی حساب می‌شود.
    val world_ids: List<Long>? = null,
    // حلقه‌ی ترندهای دایره‌ای (نسخه‌ی ۱۰، افزایشی): null یعنی پیش‌فرض
    // روشن؛ چون Gson فیلدِ غایبِ Boolean غیر-null را false می‌کند،
    // nullable گرفته شده تا نبودن فیلد، حلقه را خاموش نکند.
    val show_ring: Boolean? = null,
)
data class GenerationRequest(
    val kind: String,
    val world_id: Long? = null,
    val input_url: String? = null,
    // v25: دنیاها هم تا ۴ عکس ورودی؛ input_url همان اولی است.
    val input_urls: List<String>? = null,
)
// v20: «عکس سفارشی» — پرامپت کاربر + عکس اختیاری (input_url)؛
 // پاسخ همان GenerationCreated است.
// v25: تا ۴ عکس ورودی در عکس سفارشی و دنیاها — input_urls همه‌ی عکس‌ها و
// input_url همان اولی است (سازگاری با بک‌اند/پاسخ قدیمی). بدون عکس
// هر دو null می‌مانند و Gson اصلاً نمی‌فرستدشان (رفتار قدیمی).
data class CustomGenerationRequest(
    val prompt: String,
    val input_url: String? = null,
    val input_urls: List<String>? = null,
)
// v23: «بهبود پرامپت» — دو پیشنهاد بهتر برای پرامپت کاربر؛ فقط
// پیشنهاد است و هرگز خودکار جای پرامپت کاربر نمی‌نشیند.
data class CustomPromptSuggestRequest(val prompt: String)
data class PromptSuggestion(val fa: String = "", val en: String = "")
data class CustomPromptSuggestResponse(val suggestions: List<PromptSuggestion> = emptyList())
data class GenerationCreated(val id: Long, val status: String)
data class GenerationStatus(
    val id: Long,
    val kind: String,
    val status: String,
    val output_url: String?,
    val charged: Boolean? = null,
    val error: String? = null,
    val world_id: Long? = null,
    val world_name: String? = null,
    // نسخه‌ی ۱۰، افزایشی: ورودی خود کاربر (قبل/بعد) و تاریخ شمسی زیرنویس.
    val input_url: String? = null,
    val created_at_fa: String? = null,
    // v13: رایگان (هدیه) یا پولی؛ نبودن فیلد یعنی پاسخ قدیمی (پولی فرض نمی‌شود،
    // فقط اعلان نشان داده نمی‌شود مگر ResultGiftContext).
    val is_free: Boolean = false,
    // v14: در نگارخانه هست یا نه (هر وضعیتی)؛ اعلان ۲۴ ساعته فقط وقتی
    // نشان داده می‌شود که رایگان باشد و در نگارخانه نباشد.
    val in_gallery: Boolean = false,
)
data class Balance(
    val coins: Int,
    val free_image: Int,
)
data class Pack(
    val id: Long,
    val name: String,
    val coins: Int,
    val price_toman: Int,
    val bazaar_sku: String,
    val badge: String?,
    val pack_type: String?,
    val sort_order: Int,
    // v11 هدیه‌ی خرید (پیش‌فرض ۰ یعنی پاسخ قدیمی بدون این فیلدها هم پارس می‌شود).
    val gift_coins: Int = 0,
    val gift_scope: String? = null,
    // v17 زیبال: هر پک دو دکمه دارد (بازار + زیبال)؛ پیش‌فرض زیبال خاموش است.
    val bazaar_enabled: Boolean = true,
    val zibal_enabled: Boolean = false,
    // v17 فالبک یک‌باره: اگر روشن باشد، بعد از خطای واقعی یک درگاه،
    // دکمه‌ی درگاه دیگر یک بار نشان داده می‌شود (حتی با پرچم خاموش).
    val show_fallback_button: Boolean = false,
    // v19 (0): پرچم‌های جدا برای فلِیور مایکت — بک‌اند روی هر ۵ پک
    // می‌فرستد؛ پیش‌فرض‌ها همان پیش‌فرض‌های سرورند.
    val myket_enabled: Boolean = true,
    val myket_zibal_enabled: Boolean = false,
    val show_fallback_button_myket: Boolean = false,
    // v18 (10): قیمت اصلی (نمایشی)؛ null یعنی تخفیفی نیست و فقط
    // قیمت پرداختی نشان داده می‌شود.
    val original_price_toman: Int? = null,
)
data class PurchaseVerifyRequest(
    val pack_id: Long,
    val purchase_token: String,
    val purchase_data: String,
    val signature: String,
    // v16: شناسه‌ی ردیف pending ساخته‌شده موقع tap-buy؛ اختیاری است.
    val pending_id: Long? = null,
)
// v16: ساخت ردیف pending موقع tap-buy (قبل از بازشدن پرداخت استور)؛
// purchase_token هنوز نیست و موقع وریفای وصل می‌شود.
data class CreatePendingPurchaseRequest(val pack_id: Long)
data class PendingPurchaseCreated(val id: Long, val status: String)
// v17 زیبال: ساخت پرداخت + بررسی دوباره (recheck).
// fallback=true یعنی دکمه‌ی جایگزین یک‌باره بعد از خطای بازار است؛
// سرور فقط وقتی تنظیم show_fallback_button همان پک روشن باشد، با
// پرچم خاموش هم می‌سازد.
data class ZibalPurchaseRequest(val pack_id: Long, val fallback: Boolean = false, val store: String? = null)
data class ZibalPurchaseCreated(val purchase_id: Long, val payment_url: String, val status: String)
data class ZibalRecheckResponse(
    val id: Long,
    val status: String,
    val gift_coins: Int = 0,
    val already_credited: Boolean = false,
    val balance: Int? = null,
)
// v16: گزارش کاربر روی یک تصویر تولیدشده (UGC، قانون مایکت)؛
// reason اختیاری است و خالی هم قبول است.
data class GalleryReportRequest(val generation_id: Long, val reason: String? = null)
data class GalleryReportResponse(val id: Long, val status: String, val duplicate: Boolean = false)
data class PurchaseVerifyResponse(
    val id: Long,
    val status: String,
    val coins: Int,
    val already_credited: Boolean,
    val balance: Int,
    // v11: سکه‌ی هدیه‌ی اعطاشده در این خرید (۰ اگر هدیه‌ای نبود).
    val gift_coins: Int = 0,
)
data class PendingPurchase(
    val id: Long,
    val pack_id: Long,
    val amount_irr: Long,
    val purchase_token: String?,
    // v17 زیبال: درگاه + trackId (برای recheck موقع برگشت از مرورگر).
    val gateway: String? = null,
    val zibal_track_id: String? = null,
)

data class PaymentItem(
    val id: Long,
    val pack_name: String,
    val coins: Int,
    val amount_irr: Long,
    val status: String,
    val created_at: String?,
    val created_at_fa: String? = null,
)
data class ImageLikeRequest(val generation_id: Long)
data class LikedGeneration(
    val id: Long,
    val output_url: String?,
    val world_name: String?,
    val world_id: Long?,
    val created_at: String?,
    val status: String?,
    // نسخه‌ی ۱۰، افزایشی: تاریخ شمسی زیرنویس.
    val created_at_fa: String? = null,
    // v13: رایگان (هدیه) یا پولی (برای اعلان ۲۴ ساعته).
    val is_free: Boolean = false,
)
data class GallerySubmitRequest(val generation_id: Long)
data class GallerySubmitResponse(val id: Long, val status: String)
data class GalleryItem(
    val id: Long,
    val image_url: String,
    val generation_id: Long? = null,
    // v18 (6+7): /gallery/public این‌ها را می‌فرستد؛ نبودن‌شان یعنی
    // پاسخ قدیمی (پولی فرض می‌شود و نامی نشان داده نمی‌شود).
    val is_free: Boolean = false,
    val world_name: String? = null,
    val world_id: Long? = null,
)
// v18 (2): تیکت‌ها — قرارداد WORKLIST.md؛ وضعیت‌ها "open"/"closed".
data class MyReport(
    val id: Long,
    val generation_id: Long = 0,
    val image_url: String? = null,
    val reason: String? = null,
    val status: String? = null,
    val admin_reply: String? = null,
    val replied_at: String? = null,
    val unread: Boolean = false,
    val created_at: String? = null,
)
data class MyReportsResponse(val items: List<MyReport> = emptyList(), val unread: Int = 0)
data class TicketCreateRequest(val subject: String, val message: String)
data class TicketCreated(val id: Long, val status: String? = null)
data class TicketSummary(
    val id: Long,
    val subject: String,
    val status: String,
    val created_at: String? = null,
)
data class TicketMessage(
    val id: Long,
    val sender: String,
    val body: String,
    val created_at: String? = null,
)
data class TicketDetail(
    val id: Long,
    val subject: String,
    val status: String,
    val messages: List<TicketMessage> = emptyList(),
)
data class TicketMessageRequest(val body: String)
// v18 (4): بازسازی با کیفیت بالا — قیمتِ روز دنیا برمی‌گردد.
data class RegenerateResponse(
    val generation_id: Long = 0,
    val world_id: Long = 0,
    val input_url: String? = null,
    val coin_price: Int = 0,
)
// v25: ثبت توکن دستگاه در هر اجرا نسخه‌ی اپ و استور همین فلِیور
// (bazaar/myket از StoreConfig) را هم می‌فرستد تا «آخرین فعالیت»
// ادمین تازه شود. فیلدهای جدید افزایشی‌اند؛ پاسخ قدیمی (بدون آن‌ها)
// با همان Response<Unit> مثل قبل خوانده می‌شود.
data class DeviceTokenRequest(
    val token: String,
    val platform: String = "android",
    val app_version_code: Int = APP_VERSION_CODE,
    val store: String = StoreConfig.STORE_ID,
)
data class Announcement(val id: Long, val title: String, val body: String, val created_at: String? = null)
// v24: آیتم یکپارچه‌ی باکس/بنر پرومو (promo_items در تنظیمات عمومی)؛
// type = "box" یا "banner"، فعال‌سازی جدا برای هر فروشگاه/وب.
data class PromoItem(
    val id: Long = 0,
    val type: String? = null,
    val sort_order: Int = 0,
    val enabled_bazaar: Boolean? = null,
    val enabled_myket: Boolean? = null,
    val enabled_web: Boolean? = null,
    val title: String? = null,
    val body: String? = null,
    val icon_url: String? = null,
    val image_url: String? = null,
    val bazaar_url: String? = null,
    val site_url: String? = null,
    val custom_button_title: String? = null,
    val custom_button_url: String? = null,
    val button_title: String? = null,
    val link_url: String? = null,
)
data class PublicSettings(
    val about_us: String = "",
    val support_info: String = "",
    val bug_report_info: String = "",
    val bazaar_url: String = "",
    // v17 (S2): لینک مایکت برای فلِیور مایکت؛ خالی یعنی لینک خودکار.
    val myket_url: String = "",
    val rules_privacy: String = "",
    val entry_gift_enabled: String = "1",
    // v18 (9): پرومو مودال — عنوان/متن/شماره‌ی نمایش/روشن‌بودن از
    // تنظیمات عمومی. رشته‌ای گرفته شده‌اند تا «1»/عدد/true هر سه پارس
    // شوند (Gson مقدار رشته‌ای را به Int/Boolean تبدیل نمی‌کند)؛
    // null یعنی کلید هنوز در پاسخ نیست.
    val promo_modal_title: String? = null,
    val promo_modal_body: String? = null,
    val promo_modal_show_number: String? = null,
    val promo_modal_enabled: String? = null,
    // v19 (0): ورود با بازار در فلِیور مایکت خاموش است؟ «1» یا نبودن
    // کلید یعنی خاموش (پیش‌فرض)؛ فقط «0» یعنی روشن.
    val myket_bazaar_login_disabled: String? = null,
    // v19 (6): اسلات ۱ — بنر نورا (دو تبلیغ جدا، هر کدام روشن/عنوان/
    // متن/لینک بازار/لینک سایت)؛ اسلات ۲ — بنر ادیوری (روشن + دو شناسه).
    // رشته‌ای‌اند مثل کلیدهای پرومو؛ null یعنی کلید هنوز در پاسخ نیست.
    val slot1_ad1_enabled: String? = null,
    val slot1_ad1_title: String? = null,
    val slot1_ad1_body: String? = null,
    val slot1_ad1_bazaar_url: String? = null,
    val slot1_ad1_site_url: String? = null,
    val slot1_ad1_icon_url: String? = null,
    val slot1_ad1_enabled_myket: String? = null,
    val slot1_ad2_enabled: String? = null,
    val slot1_ad2_title: String? = null,
    val slot1_ad2_body: String? = null,
    val slot1_ad2_bazaar_url: String? = null,
    val slot1_ad2_site_url: String? = null,
    val slot1_ad2_icon_url: String? = null,
    val slot1_ad2_enabled_myket: String? = null,
    val slot1_ad2_image_url: String? = null,
    val slot2_enabled: String? = null,
    val slot2_enabled_myket: String? = null,
    val slot2_adivery_app_id: String? = null,
    val slot2_adivery_placement_id: String? = null,
    // v23: «بهبود پرامپت» در عکس سفارشی — فقط «1» یعنی دکمه نشان
    // داده شود؛ «0» یا نبودن کلید یعنی دکمه اصلاً نیست.
    val custom_prompt_improve_enabled: String? = null,
    // v25: چندعکسی دنیاها/عکس سفارشی؛ فقط «0» یعنی خاموش و
    // سقف یک عکس، نبودن کلید یعنی روشن.
    val world_multi_photo_enabled: String? = null,
    val custom_multi_photo_enabled: String? = null,
    // v24: نگهداری تصاویر + پاکت هدیه — فیلدهای رشته‌ای تنظیمات
    // («1»/«0» و عدد به‌صورت رشته)؛ null یعنی کلید در پاسخ نیست.
    val retention_paid_enabled: String? = null,
    val retention_paid_days: String? = null,
    val retention_free_enabled: String? = null,
    val retention_free_hours: String? = null,
    val welcome_packet_enabled: String? = null,
    val welcome_packet_coins: String? = null,
    val welcome_packet_text: String? = null,
    // v24: باکس/بنر یکپارچه؛ خالی/نبودن یعنی رفتار قدیمی slot1_*.
    val promo_items: List<PromoItem>? = null,
    // جای تبلیغ‌ها زیر ترند چندم (۱ تا ۵) از تنظیمات ادمین؛
    // نبودن کلید یعنی پیش‌فرض: چرخه زیر ترند ۱، ادیوری زیر ترند ۴.
    val promo_items_after_trend: String? = null,
    val adivery_after_trend: String? = null,
)

interface ApiService {
    @POST("auth/otp/request")
    suspend fun otpRequest(@Body b: OtpRequest): Response<Unit>

    @POST("auth/otp/verify")
    suspend fun otpVerify(@Body b: OtpVerify): TokenResponse

    // v13: Bazaar native login + link + soft update-prompt config.
    @POST("auth/bazaar")
    suspend fun bazaarLogin(@Body b: BazaarLoginRequest): TokenResponse

    @POST("auth/bazaar/link")
    suspend fun linkBazaar(@Body b: BazaarLinkRequest): BazaarLinkResponse

    @GET("app-config")
    suspend fun appConfig(): AppConfig

    @GET("auth/me")
    suspend fun me(): MeResponse

    // v24: تازه‌سازی توکن (interceptor روی ۴۰۱ خودش صدایش می‌زند؛
    // این متد برای کامل‌بودن قرارداد است).
    @POST("auth/refresh")
    suspend fun refresh(@Body b: RefreshRequest): RefreshResponse

    // v24: گرفتن پاکت هدیه با ضربه‌ی کاربر؛ خطا یعنی گرفته نشد.
    @POST("me/welcome-packet/claim")
    suspend fun claimWelcomePacket(): WelcomePacketClaimResponse

    @GET("categories")
    suspend fun categories(): List<Category>

    @GET("worlds")
    suspend fun worlds(): List<World>

    @GET("worlds/{id}")
    suspend fun world(@Path("id") id: Long): World

    @GET("trends")
    suspend fun trends(): List<Trend>

    @GET("favorites")
    suspend fun favorites(): List<World>

    @POST("favorites")
    suspend fun addFavorite(@Body b: FavoriteRequest): Response<Unit>

    @DELETE("favorites/{worldId}")
    suspend fun removeFavorite(@Path("worldId") worldId: Long): Response<Unit>

    @GET("image-likes")
    suspend fun imageLikes(): List<LikedGeneration>

    @POST("image-likes")
    suspend fun likeImage(@Body b: ImageLikeRequest): Response<Unit>

    @DELETE("image-likes/{generationId}")
    suspend fun unlikeImage(@Path("generationId") generationId: Long): Response<Unit>

    @POST("generations")
    suspend fun createGeneration(@Body b: GenerationRequest): GenerationCreated

    // v20: «عکس سفارشی» — پرامپت + عکس اختیاری؛ اعتبارسنجی (خالی /
    // بلند / کلمه‌ی ممنوعه) سمت سرور است و خطایش در بدنه‌ی «error» می‌آید.
    @POST("generations/custom")
    suspend fun createCustomGeneration(@Body b: CustomGenerationRequest): GenerationCreated

    // v23: «بهبود پرامپت» — دو نسخه‌ی بهتر از پرامپت کاربر؛ رایگان
    // است (سکه‌ای کم نمی‌شود) و انتخاب با خود کاربر است.
    @POST("custom-prompt/suggest")
    suspend fun suggestCustomPrompt(
        @Body b: CustomPromptSuggestRequest,
    ): CustomPromptSuggestResponse

    // v20: ۱۰ پرامپت سفارشیِ اخیر کاربر، بدون تکرار، جدیدترین اول.
    @GET("generations/custom/prompts")
    suspend fun myCustomPrompts(): List<String>

    // v18 (1): ساخت تک‌مرحله‌ای — آپلود + ساخت در یک تماس؛
    // world_id فیلد فرم است، file فایل عکس. v25: تا ۴ بخش file
    // برای دنیاها؛ تک‌فایل دقیقاً همان قرارداد قبلی است.
    @Multipart
    @POST("generations/with_image")
    suspend fun createGenerationWithImage(
        @Part files: List<MultipartBody.Part>,
        @Part("world_id") worldId: RequestBody,
    ): GenerationCreated

    @GET("generations/{id}")
    suspend fun generation(@Path("id") id: Long): GenerationStatus

    // v18 (4): بازسازی — ورودی اصلی + قیمتِ روز دنیا.
    @GET("generations/{id}/regenerate")
    suspend fun regenerate(@Path("id") id: Long): RegenerateResponse

    @GET("generations/mine")
    suspend fun myGenerations(): List<GenerationStatus>

    @GET("coins/balance")
    suspend fun balance(): Balance

    @GET("coins/packs")
    suspend fun packs(): List<Pack>

    @POST("coins/purchases/verify")
    suspend fun verifyPurchase(@Body b: PurchaseVerifyRequest): PurchaseVerifyResponse

    // v16: ردیف pending موقع tap-buy، پیش از پرداخت استور.
    @POST("coins/purchases")
    suspend fun createPendingPurchase(@Body b: CreatePendingPurchaseRequest): PendingPurchaseCreated

    // v17 زیبال: ساخت پرداخت + بررسی دوباره (recheck).
    @POST("coins/purchases/zibal")
    suspend fun createZibalPurchase(@Body b: ZibalPurchaseRequest): ZibalPurchaseCreated

    @POST("coins/purchases/{id}/zibal/recheck")
    suspend fun recheckZibalPurchase(@Path("id") id: Long): ZibalRecheckResponse

    // v16: گزارش UGC روی یک تصویر تولیدشده.
    @POST("gallery/reports")
    suspend fun reportGeneration(@Body b: GalleryReportRequest): GalleryReportResponse

    @GET("coins/purchases/pending")
    suspend fun pendingPurchases(): List<PendingPurchase>

    @GET("coins/purchases/mine")
    suspend fun myPurchases(): List<PaymentItem>

    @POST("gallery/submit")
    suspend fun gallerySubmit(@Body b: GallerySubmitRequest): GallerySubmitResponse

    @GET("gallery/mine")
    suspend fun myGallery(): List<GalleryItem>

    @GET("gallery/public")
    suspend fun publicGallery(): List<GalleryItem>

    @GET("app/settings")
    suspend fun publicSettings(): PublicSettings

    // v18 (2): تیکت‌ها.
    @POST("tickets")
    suspend fun createTicket(@Body b: TicketCreateRequest): TicketCreated

    @GET("my/reports")
    suspend fun myReports(): MyReportsResponse

    @POST("my/reports/read")
    suspend fun myReportsRead(): retrofit2.Response<Unit>

    @GET("tickets")
    suspend fun tickets(): List<TicketSummary>

    @GET("tickets/{id}")
    suspend fun ticket(@Path("id") id: Long): TicketDetail

    @POST("tickets/{id}/messages")
    suspend fun sendTicketMessage(
        @Path("id") id: Long,
        @Body b: TicketMessageRequest,
    ): Response<Unit>

    @POST("device-tokens/register")
    suspend fun registerDeviceToken(@Body b: DeviceTokenRequest): Response<Unit>

    @GET("announcements")
    suspend fun announcements(): List<Announcement>
}

object Api {
    /** v24: قفل تازه‌سازی توکن — چند درخواست هم‌زمانِ ۴۰۱ فقط یک
     *  refresh می‌زنند و بقیه با توکن تازه تکرار می‌شوند. */
    private val refreshLock = Any()

    /** v24: یک بار POST auth/refresh با refresh_token ذخیره‌شده؛
     *  موفق یعنی توکن (و refresh_token جدید) در Session نشست. با
     *  کلاینتِ بدون interceptor صدا زده می‌شود تا حلقه نسازد. */
    private fun refreshTokens(): Boolean {
        val refreshToken = Session.refreshToken ?: return false
        return try {
            val body = JSONObject().put("refresh_token", refreshToken).toString()
                .toRequestBody("application/json".toMediaType())
            val req = Request.Builder().url("${BASE_URL}auth/refresh").post(body).build()
            OkHttpClient().newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return false
                val json = JSONObject(resp.body?.string() ?: return false)
                val newToken = json.optString("token").takeIf { it.isNotBlank() }
                    ?: return false
                Session.token = newToken
                json.optString("refresh_token").takeIf { it.isNotBlank() }?.let {
                    Session.refreshToken = it
                }
                true
            }
        } catch (_: Exception) {
            false
        }
    }

    /** احراز هویت + v24 تازه‌سازی روی ۴۰۱: درخواستِ ۴۰۱ یک بار با
     *  توکن تازه تکرار می‌شود (نشان X-Auth-Retry جلوی حلقه را
     *  می‌گیرد)؛ endpointهای auth مستثنا هستند تا خودِ ورود/رفرش
     *  وارد چرخه نشود. شکست refresh یعنی همان پاسخ ۴۰۱ اصلی. */
    private val authInterceptor = Interceptor { chain ->
        val original = chain.request()
        val sentToken = token
        val req = original.newBuilder().apply {
            sentToken?.let { header("Authorization", "Bearer $it") }
        }.build()
        val response = chain.proceed(req)
        val path = original.url.encodedPath
        if (response.code != 401 ||
            original.header("X-Auth-Retry") != null ||
            "/auth/" in path ||
            Session.refreshToken == null
        ) {
            return@Interceptor response
        }
        val refreshed = synchronized(refreshLock) {
            // اگر رشته‌ی دیگری همین حالا تازه کرده، دوباره refresh نزن.
            if (token != null && token != sentToken) true else refreshTokens()
        }
        if (!refreshed || token == null) return@Interceptor response
        response.close()
        val retry = original.newBuilder()
            .header("Authorization", "Bearer ${token}")
            .header("X-Auth-Retry", "1")
            .build()
        chain.proceed(retry)
    }

    /** v24: بک‌اند بعضی پرچم‌ها/عددها را رشته‌ای می‌فرستد («1»/«45»)
     *  و بعضی را واقعی (true/45)؛ Gson خام روی ناهماهنگی کل پاسخ را
     *  می‌شکند، پس Boolean/Int/Long هر دو شکل را می‌پذیرند. */
    private val flexibleBoolean = object : JsonDeserializer<Boolean> {
        override fun deserialize(
            json: JsonElement,
            typeOfT: Type,
            context: JsonDeserializationContext,
        ): Boolean = when {
            json.isJsonNull -> false
            json.isJsonPrimitive && json.asJsonPrimitive.isBoolean -> json.asBoolean
            json.isJsonPrimitive && json.asJsonPrimitive.isNumber -> json.asInt != 0
            else -> json.asString.let {
                it == "1" || it.equals("true", ignoreCase = true)
            }
        }
    }
    private val flexibleInt = object : JsonDeserializer<Int> {
        override fun deserialize(
            json: JsonElement,
            typeOfT: Type,
            context: JsonDeserializationContext,
        ): Int = when {
            json.isJsonNull -> 0
            json.isJsonPrimitive && json.asJsonPrimitive.isNumber -> json.asInt
            json.isJsonPrimitive && json.asJsonPrimitive.isBoolean ->
                if (json.asBoolean) 1 else 0
            else -> json.asString.toIntOrNull() ?: 0
        }
    }
    private val flexibleLong = object : JsonDeserializer<Long> {
        override fun deserialize(
            json: JsonElement,
            typeOfT: Type,
            context: JsonDeserializationContext,
        ): Long = when {
            json.isJsonNull -> 0L
            json.isJsonPrimitive && json.asJsonPrimitive.isNumber -> json.asLong
            json.isJsonPrimitive && json.asJsonPrimitive.isBoolean ->
                if (json.asBoolean) 1L else 0L
            else -> json.asString.toLongOrNull() ?: 0L
        }
    }

    private val gson = GsonBuilder()
        .registerTypeAdapter(Boolean::class.java, flexibleBoolean)
        .registerTypeAdapter(Boolean::class.javaPrimitiveType, flexibleBoolean)
        .registerTypeAdapter(Int::class.java, flexibleInt)
        .registerTypeAdapter(Int::class.javaPrimitiveType, flexibleInt)
        .registerTypeAdapter(Long::class.java, flexibleLong)
        .registerTypeAdapter(Long::class.javaPrimitiveType, flexibleLong)
        .create()

    /** کلاینت مشترک (با interceptor احراز/رفرش) — آپلود هم از همین
     *  می‌گذرد تا ۴۰۱ آپلود هم یک بار refresh و تکرار شود. */
    val client: OkHttpClient = OkHttpClient.Builder()
        .addInterceptor(authInterceptor)
        .build()

    /** v25 rebuild: فقط درخواست‌های آپلود عکس مهلت دو دقیقه‌ای دارند؛
     *  بقیه‌ی API با همان مهلت پیش‌فرض قبلی می‌ماند. کلاینت آپلود از
     *  کلاینت مشترک ساخته می‌شود تا احراز و refresh روی ۴۰۱ حفظ شود. */
    internal val uploadClient: OkHttpClient = client.newBuilder()
        .writeTimeout(UPLOAD_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .readTimeout(UPLOAD_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .build()

    val service: ApiService = Retrofit.Builder()
        .baseUrl(BASE_URL)
        .client(client)
        .addConverterFactory(GsonConverterFactory.create(gson))
        .build()
        .create(ApiService::class.java)

    private val uploadService: ApiService = Retrofit.Builder()
        .baseUrl(BASE_URL)
        .client(uploadClient)
        .addConverterFactory(GsonConverterFactory.create(gson))
        .build()
        .create(ApiService::class.java)

    /** آپلود فایل ورودی (سلفی) به endpoint ‎/uploads بک‌اند خود اپ.
     *  دلیل رد خوانده می‌شود تا کاربر به‌جای پیام کلی، علت را بفهمد:
     *  فایل بزرگ‌تر از سقف → upload_too_big، ۴۰۰ دیگر → upload_conversion،
     *  بقیه‌ی کدها → upload_failed. هیچ‌کدام متن خام به کاربر نمی‌رسد
     *  (نگاشت در userError انجام می‌شود). */
    suspend fun uploadFile(file: java.io.File): String {
        val tokenValue = token ?: throw IllegalStateException("login required")
        if (file.length() > UPLOAD_MAX_BYTES) throw RuntimeException("upload_too_big")
        return withContext(Dispatchers.IO) {
            // v25 rebuild: کوچک‌کردن پیش از آپلود + مهلت دو دقیقه‌ای.
            val prepared = prepareUploadImage(file)
            try {
                val body = MultipartBody.Builder()
                    .setType(MultipartBody.FORM)
                    .addFormDataPart(
                        "file",
                        prepared.file.name,
                        prepared.file.asRequestBody(
                            "application/octet-stream".toMediaType(),
                        ),
                    )
                    .build()
                val req = Request.Builder()
                    .url("${BASE_URL}uploads")
                    .addHeader("Authorization", "Bearer $tokenValue")
                    .post(body)
                    .build()
                uploadClient.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        val bodyText = try {
                            resp.body?.string() ?: ""
                        } catch (_: Exception) {
                            ""
                        }
                        if (resp.code == 400 && bodyText.contains("file too large")) {
                            throw RuntimeException("upload_too_big")
                        }
                        if (resp.code == 400) {
                            throw RuntimeException("upload_conversion")
                        }
                        throw RuntimeException("upload_failed")
                    }
                    JSONObject(resp.body?.string() ?: "").getString("url")
                }
            } finally {
                prepared.cleanup()
            }
        }
    }

    /** v18 (1): ساخت تک‌مرحله‌ای — همان فایل ورودی + world_id در یک
     *  تماس به ‎/generations/with_image؛ جایگزین uploadFile +
     *  createGeneration در صفحه‌ی ساخت (ادغام ورودی یتیم را می‌بندد).
     *  سقف حجم سمت کاربر مثل قبل چک می‌شود؛ ۴۰۲/۴۰۱ را فراخواننده
     *  مثل قبل مدیریت می‌کند. uploadFile می‌ماند (برای نسخه‌های
     *  قدیمیِ کد و مسیر /uploads سرور دست نخورده است). */
    suspend fun createGenerationWithImage(
        file: java.io.File,
        worldId: Long,
    ): GenerationCreated = createGenerationWithImages(listOf(file), worldId)

    /** v25: ساخت دنیای چندعکسی در همان تماس تک‌مرحله‌ای؛ حداکثر
     *  ۴ فایل، هر کدام با نام بخش file. سقف حجم هر فایل مثل قبل.
     *  v25 rebuild: هر عکس پیش از آپلود کوچک می‌شود و درخواست با
     *  مهلت دو دقیقه‌ای آپلود می‌رود؛ قرارداد سرور همان قبلی است. */
    suspend fun createGenerationWithImages(
        files: List<java.io.File>,
        worldId: Long,
    ): GenerationCreated {
        require(files.isNotEmpty()) { "at least one image required" }
        require(files.size <= 4) { "at most four images" }
        if (files.any { it.length() > UPLOAD_MAX_BYTES }) {
            throw RuntimeException("upload_too_big")
        }
        val prepared = withContext(Dispatchers.IO) {
            files.map { prepareUploadImage(it) }
        }
        try {
            val parts = prepared.map { item ->
                MultipartBody.Part.createFormData(
                    "file",
                    item.file.name,
                    item.file.asRequestBody("application/octet-stream".toMediaType()),
                )
            }
            val wid = worldId.toString().toRequestBody("text/plain".toMediaType())
            return uploadService.createGenerationWithImage(parts, wid)
        } finally {
            prepared.forEach { it.cleanup() }
        }
    }
}

/** پیام فارسی ساده برای خطای ساخت؛ بدنه‌ی خام provider هرگز به کاربر نشان داده نمی‌شود.
 *  خطاهای بدون نگاشت (از جمله تایم‌اوت خواندن از provider) → «ناموفق تولید عکس». */
fun friendlyGenerationError(raw: String?): String {
    if (raw == null) return "ناموفق تولید عکس"
    // رد ایمنی — همه‌ی مدل‌ها، هدیه و پولی: GapGPT با
    // content_policy_violation / safety system، کلاین با کد ۳۰۳۰
    // (Your output has been flagged)؛ هر دو یعنی همان ترکیب
    // دنیا+عکس دوباره هم رد می‌شود، پس کاربر باید دنیای دیگری بگیرد.
    if (raw.contains("content_policy_violation") || raw.contains("safety system") ||
        raw.contains("3030") || raw.contains("has been flagged") ||
        raw.contains("مطابق با قوانین")) {
        return "پرامپت مورد نظر مطابق با قوانین نیست لطفا پرامپت رو تغییر بدید"
    }
    if (raw.contains("provider http")) {
        return "ساخت ناموفق بود (خطای سرویس‌دهنده)؛ دوباره تلاش کن"
    }
    return "ناموفق تولید عکس"
}

/** v24: برچسب‌های نگهداری تصویر از تنظیمات عمومی — حذف رایگان فعال
 *  و ساعت>۰ یعنی برچسب ساعت رایگان؛ حذف پولی فعال و روز>۰ یعنی
 *  برچسب روز پولی؛ هر کدام غیرفعال/صفر/نبودن کلید باشد برچسبش
 *  نمی‌آید و هر دو غیرفعال یعنی هیچ برچسبی. متن ثابت قدیمی
 *  («فقط ۲۴ ساعت») دیگر نیست. */
data class RetentionLabels(val free: String?, val paid: String?)

fun retentionLabels(settings: PublicSettings?): RetentionLabels {
    fun on(v: String?): Boolean =
        v != null && v != "0" && !v.equals("false", ignoreCase = true)
    val freeHours = settings?.retention_free_hours?.toIntOrNull() ?: 0
    val paidDays = settings?.retention_paid_days?.toIntOrNull() ?: 0
    return RetentionLabels(
        free = if (on(settings?.retention_free_enabled) && freeHours > 0) {
            "هدیه را دانلود کن؛ فقط $freeHours ساعت می‌ماند"
        } else {
            null
        },
        paid = if (on(settings?.retention_paid_enabled) && paidDays > 0) {
            "فقط $paidDays روز می‌ماند؛ دانلودش کن"
        } else {
            null
        },
    )
}
