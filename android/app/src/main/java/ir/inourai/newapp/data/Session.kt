package ir.inourai.newapp.data

import android.content.Context
import android.content.SharedPreferences
import android.util.Base64
import androidx.compose.runtime.mutableStateOf
import org.json.JSONObject

/** نگهداری ساده‌ی توکن (برای نسخه‌ی اول؛ بعداً DataStore). */
object Session {
    private lateinit var prefs: SharedPreferences

    fun init(context: Context) {
        prefs = context.getSharedPreferences("session", Context.MODE_PRIVATE)
        darkThemeState.value = prefs.getBoolean("dark_theme", false)
        // v19 (1): ارتقا از نسخه‌ی قدیمی — توکن از قبل ذخیره است و
        // setter آن اجرا نمی‌شود؛ شناسه را همان‌جا از توکن بخوان.
        if (userId == null) {
            userId = decodeUserId(prefs.getString("token", null))
        }
    }

    var token: String?
        get() = if (::prefs.isInitialized) prefs.getString("token", null) else null
        set(value) {
            prefs.edit().putString("token", value).apply()
            // v19 (1): شناسه‌ی کاربر از sub توکن JWT خوانده می‌شود
            // (سرور /auth/me شناسه برنمی‌گرداند)؛ فقط برای payload خرید
            // است، نه احراز هویت — امضا اینجا بررسی نمی‌شود.
            userId = decodeUserId(value)
        }

    /** v19 (1): شناسه‌ی کاربر همین نشست (از sub توکن)؛ null یعنی
     *  لاگین نکرده یا توکن خوانا نیست — آن‌وقت payload خالی می‌ماند
     *  (رفتار قدیمی). */
    var userId: Long?
        get() = if (::prefs.isInitialized) {
            val v = prefs.getLong("user_id", -1L)
            if (v < 0) null else v
        } else null
        set(value) {
            if (::prefs.isInitialized) {
                prefs.edit().putLong("user_id", value ?: -1L).apply()
            }
        }

    /** v19 (1): قالب payload خرید — «user:<id>»؛ بک‌اند همین قالب را
     *  پارس می‌کند. خالی یعنی شناسه‌ای در دست نیست. */
    fun developerPayload(): String {
        val id = userId ?: return ""
        return "user:$id"
    }

    private fun decodeUserId(jwt: String?): Long? {
        return try {
            val parts = jwt?.split(".") ?: return null
            if (parts.size < 2) return null
            val payload = String(
                Base64.decode(parts[1], Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING),
                Charsets.UTF_8,
            )
            JSONObject(payload).optLong("sub", -1L).takeIf { it >= 0 }
        } catch (_: Exception) {
            null
        }
    }

    /** v24: توکن تازه‌سازی نشست — کنار توکن اصلی نگه داشته می‌شود؛
     *  interceptor روی ۴۰۱ با همین توکن تازه می‌گیرد. */
    var refreshToken: String?
        get() = if (::prefs.isInitialized) prefs.getString("refresh_token", null) else null
        set(value) {
            if (::prefs.isInitialized) {
                prefs.edit().putString("refresh_token", value).apply()
            }
        }

    fun logout() {
        // v24: خروج هر دو توکن را پاک می‌کند.
        prefs.edit().remove("token").remove("refresh_token").remove("user_id").apply()
        justRegistered = false
        loginWelcomePacket = null
        loginEntryGiftEnabled = null
        BalanceStore.clear()
    }

    /** تازه ثبت‌نام کرده (برای توست هدیه‌ی ورود)؛ فقط در حافظه است. */
    var justRegistered: Boolean = false

    /** v24: وضعیت پاکت هدیه و عکس هدیه از پاسخ ورود — برای مودال
     *  اولین ورود؛ وضعیت ماندگار از auth/me خوانده می‌شود. فقط در
     *  حافظه است. */
    var loginWelcomePacket: WelcomePacket? = null
    var loginEntryGiftEnabled: Boolean? = null

    /** v18 (9): شماره‌ی نمایشِ پرومویی که کاربر دیده (همان
     *  SharedPreferences توکن)؛ مودال وقتی نشان داده می‌شود که شماره‌ی
     *  سرور بزرگ‌تر باشد. */
    var promoSeenShowNumber: Int
        get() = if (::prefs.isInitialized) prefs.getInt("promo_seen_show_number", 0) else 0
        set(value) {
            prefs.edit().putInt("promo_seen_show_number", value).apply()
        }

    /** v18 (8): تم تاریک دستی (پیش‌فرض روشن)؛ همان SharedPreferences
     *  توکن، کلید "dark_theme". darkThemeState حالتِ قابل‌مشاهده برای
     *  بازترکیب AppTheme است. */
    val darkThemeState = mutableStateOf(false)

    var darkTheme: Boolean
        get() = darkThemeState.value
        set(value) {
            darkThemeState.value = value
            if (::prefs.isInitialized) {
                prefs.edit().putBoolean("dark_theme", value).apply()
            }
        }
}
