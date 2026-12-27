package ir.inourai.newapp
import ir.inourai.newapp.ui.theme.themed

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import com.google.firebase.messaging.FirebaseMessaging
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.width
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material.icons.rounded.NotificationsOff
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.unit.LayoutDirection
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.farsitel.bazaar.core.BazaarSignIn
import com.farsitel.bazaar.core.callback.BazaarSignInCallback
import com.farsitel.bazaar.updater.BazaarUpdater
import com.farsitel.bazaar.updater.NewVersionState
import com.farsitel.bazaar.updater.OnInstallDownloadedUpdateResult
import com.farsitel.bazaar.updater.OnNewVersionStateResult
import ir.inourai.newapp.billing.Billing
import ir.inourai.newapp.billing.StoreConfig
import ir.inourai.newapp.data.Api
import ir.inourai.newapp.data.BazaarLinkRequest
import ir.inourai.newapp.data.DeviceTokenRequest
import ir.inourai.newapp.data.GenerationTracker
import ir.inourai.newapp.data.PublicSettings
import ir.inourai.newapp.data.Session
import ir.inourai.newapp.ui.screens.CreateImageScreen
import ir.inourai.newapp.ui.screens.CustomPromptScreen
import ir.inourai.newapp.ui.screens.GalleryReset
import ir.inourai.newapp.ui.screens.GalleryScreen
import ir.inourai.newapp.ui.screens.HomeScreen
import ir.inourai.newapp.ui.screens.LoginScreen
import ir.inourai.newapp.ui.screens.MyMediaReset
import ir.inourai.newapp.ui.screens.MyMediaScreen
import ir.inourai.newapp.ui.screens.NewTicketScreen
import ir.inourai.newapp.ui.screens.ProfileRefresh
import ir.inourai.newapp.ui.screens.ProfileScreen
import ir.inourai.newapp.ui.screens.ResultScreen
import ir.inourai.newapp.ui.screens.ResultSwipeContext
import ir.inourai.newapp.ui.screens.SearchScreen
import ir.inourai.newapp.ui.screens.SplashScreen
import ir.inourai.newapp.ui.screens.TicketDetailScreen
import ir.inourai.newapp.ui.screens.TicketsListScreen
import ir.inourai.newapp.ui.screens.WorldsScreen
import ir.inourai.newapp.ui.theme.AppTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// نسخه‌ی اول فقط تصویر است؛ بخش صدا پارک شده و هیچ صفحه/آیتم صدایی ندارد.
object Dest {
    const val HOME = "home"
    const val SEARCH = "search"
    // v20: «عکس سفارشی» — جای تب جستجو در نوار پایین؛ جستجو از
    // آیکون بالای خانه باز می‌شود (مقصد SEARCH سر جایش است).
    const val CUSTOM_PROMPT = "custom_prompt"
    const val MY_MEDIA = "my_media"
    const val GALLERY = "gallery"
    const val PROFILE = "profile"
    const val WORLDS = "worlds"
    const val CREATE_IMAGE = "create_image/{worldId}"
    const val LOGIN = "login"
    const val RESULT = "result/{genId}?fresh={fresh}"
    // v18 (2): تیکت‌ها.
    const val TICKETS = "tickets"
    const val TICKET_DETAIL = "ticket/{ticketId}"
    const val TICKET_NEW = "ticket_new"
}

class MainActivity : ComponentActivity() {
    companion object {
        /** از نوتیفیکیشن «تصویرت آماده شد»: بازکردن مستقیم نتیجه. */
        const val EXTRA_GEN_ID = "gen_id"
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        installCrashHandler(this)
        // رابط فارسی است؛ جهت را سراسری راست‌به‌چپ می‌کنیم تا نوار پایین و
        // ردیف‌ها روی گوشی‌هایی با زبان سیستم چپ‌به‌راست هم برعکس نشوند.
        window.decorView.layoutDirection = android.view.View.LAYOUT_DIRECTION_RTL
        Session.init(this)
        val genId = intent.getLongExtra(EXTRA_GEN_ID, -1L)
        // اگر اجرای قبلی کرش کرده، گزارشش را «قبل» از شروع رابط کاربری نشان
        // بده تا حتی کرشِ موقع بازشدن هم قابل خواندن/کپی باشد. بعد از ادامه،
        // گزارش پاک می‌شود تا اجرای بعدی دوباره نشان داده نشود.
        val crash = readCrashLog(this)
        if (crash != null) {
            val scroll = android.widget.ScrollView(this)
            val tv = android.widget.TextView(this)
            tv.text = crash
            tv.textSize = 12f
            tv.setPadding(32, 24, 32, 24)
            scroll.addView(tv)
            android.app.AlertDialog.Builder(this)
                .setTitle("گزارش کرش اجرای قبلی")
                .setView(scroll)
                .setPositiveButton("کپی گزارش") { _, _ ->
                    val cm = getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
                    cm.setPrimaryClip(android.content.ClipData.newPlainText("crash", crash))
                    clearCrashLog(this)
                    setContent { App(initialGenId = genId) }
                }
                .setNegativeButton("ادامه") { _, _ ->
                    clearCrashLog(this)
                    setContent { App(initialGenId = genId) }
                }
                .setCancelable(false)
                .show()
        } else {
            setContent { App(initialGenId = genId) }
        }
    }

    override fun onDestroy() {
        Billing.disconnect()
        super.onDestroy()
    }
}

@Composable
fun App(initialGenId: Long = -1L) {
    val nav = rememberNavController()
    // جابه‌جایی تب‌ها بدون انباشتن پشته و بدون لگد: تک‌نمونه، بازیابی حالت، گذر fade.
    val navToTab: (String) -> Unit = { dest ->
        nav.navigate(dest) {
            launchSingleTop = true
            restoreState = true
            popUpTo(nav.graph.startDestinationId) { saveState = true }
        }
    }
    // ضربه به زبانه: اگر مقصد همین حالا در پشته هست (مثلاً «تصاویر من»
    // زیر «دنیاها» یا «ساخت عکس»)، اول با popBackStack به همان نمونه‌ی
    // موجود برمی‌گردیم — دقیقاً رفتار دکمه‌ی برگشت سیستم که کار می‌کند —
    // و فقط وقتی در پشته نیست از navToTab استفاده می‌کنیم. مسیر
    // نابود-و-بازسازی navToTab از روی «دنیاها» روی دستگاه صفحه‌ی
    // تصاویر من را نشان نمی‌داد؛ این مسیر آن را دور می‌زند. باس‌های
    // ریست برای حالت «همین حالا روی همان زبانه‌ایم» سر جایشان می‌مانند.
    val goToTab: (String) -> Unit = { dest ->
        if (!nav.popBackStack(dest, inclusive = false)) {
            navToTab(dest)
        }
    }
    val backStack by nav.currentBackStackEntryAsState()
    val route = backStack?.destination?.route
    // v21 (4): تورِ اطمینانِ رسیدن به پروفایل — هر وقت مقصدِ جاری
    // پروفایل شد (تب، دکمه‌ی برگشت، یا هر راهِ دیگر)، سیگنالِ رفرش
    // فرستاده می‌شود تا موجودی و سابقه تازه شوند. فقط روی تغییرِ مقصد
    // اجرا می‌شود (LaunchedEffect(route))، پس ماندن روی پروفایل
    // فراخوانیِ اضافه ندارد. مکانیزمِ اصلی عدد سکه این نیست؛
    // BalanceStore همان لحظه‌ی موفقیت وریفای نوشته می‌شود.
    var unreadReplies by remember { mutableStateOf(0) }
    LaunchedEffect(route) {
        if (route == Dest.PROFILE) ProfileRefresh.request()
        // v23: نشان قرمز تب پروفایل برای پاسخ خوانده‌نشده گزارش
        if (Session.token != null) {
            unreadReplies = try { Api.service.myReports().unread } catch (_: Exception) { unreadReplies }
        }
    }
    var showSplash by rememberSaveable { mutableStateOf(true) }
    val showNav = route != Dest.LOGIN && route != Dest.RESULT && !showSplash
    // v23: وضعیت ساخت در جریان برای دکمه‌ی شناور روی همه‌ی صفحه‌ها.
    val genState by GenerationTracker.state.collectAsState()
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    // فقط نتیجه‌ی درخواست مجوز اعلان؛ ردشدن هیچ کار دیگری نمی‌کند.
    val notifPermLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { }

    // اسپلش اول اپ: ۲ ثانیه، یا با ضربه رد می‌شود.
    LaunchedEffect(Unit) {
        delay(2000)
        showSplash = false
    }

    // بازیابی خریدهای ناتمام موقع شروع اپ (فقط وقتی لاگین کرده باشد):
    // خریدهای owned بازار دوباره به سرور فرستاده و (یک‌بار) شارژ و consume می‌شوند.
    // v16: شکست دیگر بی‌صدا بلعیده نمی‌شود — لاگ می‌شود و بنر خطا به
    // کاربر نشان داده می‌شود تا خرید گم‌شده دیده شود، نه پنهان.
    var recoveryError by remember { mutableStateOf<String?>(null) }
    // v24: این اثر با عوض‌شدن توکن (ورود تازه) هم دوباره اجرا
    // می‌شود، پس بازیابی بعد از ورود هم همین‌جاست: اول توکن‌های
    // ذخیره‌شده، بعد خریدهای مصرف‌نشده‌ی استور.
    LaunchedEffect(Session.token) {
        if (Session.token != null) {
            scope.launch {
                try {
                    Billing.retryPendingVerify(context)
                } catch (e: Exception) {
                    Log.e("ChehreSaz", "retryPendingVerify failed", e)
                }
                try {
                    Billing.recoverPurchases(context)
                } catch (e: Exception) {
                    Log.e("ChehreSaz", "recoverPurchases failed", e)
                    recoveryError = "بازیابی خرید ناتمام ناموفق بود؛ دوباره تلاش کن"
                }
            }
        }
    }

    // همگام‌سازی توکن FCM + درخواست یک‌باره‌ی مجوز اعلان (فقط وقتی لاگین کرده باشد).
    // مجوز فقط وقتی درخواست می‌شود که داده نشده باشد و در این نصب هنوز
    // درخواست نشده باشد (پرچم chehre_prefs/notif_perm_asked)؛ ردشدن یعنی هیچ‌کاری.
    // ارسال توکن best-effort است و هرگز UI را مسدود یا کرش نمی‌کند.
    LaunchedEffect(Session.token) {
        if (Session.token == null) return@LaunchedEffect
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                val granted = ContextCompat.checkSelfPermission(
                    context, Manifest.permission.POST_NOTIFICATIONS,
                ) == PackageManager.PERMISSION_GRANTED
                val prefs = context.getSharedPreferences("chehre_prefs", android.content.Context.MODE_PRIVATE)
                if (!granted && !prefs.getBoolean("notif_perm_asked", false)) {
                    prefs.edit().putBoolean("notif_perm_asked", true).apply()
                    notifPermLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                }
            }
        } catch (_: Exception) {
        }
        try {
            FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
                if (!task.isSuccessful) return@addOnCompleteListener
                val fcmToken = task.result ?: return@addOnCompleteListener
                scope.launch {
                    try {
                        Api.service.registerDeviceToken(DeviceTokenRequest(fcmToken))
                    } catch (_: Exception) {
                    }
                }
            }
        } catch (_: Exception) {
        }
    }

    // بنر اعلان (نسخه‌ی ۱۲): در هر بار بازگشت به اپ بررسی می‌شود؛ اگر
    // اعلان‌ها خاموش باشند، یک بنر ساده بالای صفحه می‌آید (فقط
    // اطلاع‌رسانی به کاربر، بدون هیچ گزارشی به ادمین). بستن بنر فقط
    // برای همین اجراست؛ در اجرای بعدی دوباره بررسی می‌شود. بازگشت از
    // تنظیمات هم دوباره بررسی می‌کند تا بنر بی‌درنگ محو شود.
    var notificationsEnabled by remember { mutableStateOf(true) }
    var notifBannerDismissed by remember { mutableStateOf(false) }
    val lifecycleOwner = LocalLifecycleOwner.current
    // v13 (یک بار در هر اجرا): اتصال خودکار حساب بازار برای کاربرانی
    // که با موبایل وارد شده‌اند + بررسی نسخه‌ی حداقلی برای اعلان
    // به‌روزرسانی. هر دو بی‌صدا و fail-open هستند؛ هیچ‌کدام کاربر را
    // مسدود نمی‌کند و هیچ پیامکی فرستاده نمی‌شود.
    var showUpdateDialog by remember { mutableStateOf(false) }
    // v19 (9): تایید دیالوگِ به‌روزرسانی از راه BazaarUpdater (فقط
    // فلِیور بازار)؛ false یعنی همان intent قدیمی bazaar://details.
    var updateViaBazaarUpdater by remember { mutableStateOf(false) }
    // v17 (S2): تنظیمات عمومی برای لینک مایکت در دیالوگ به‌روزرسانی.
    var pubSettings by remember { mutableStateOf(PublicSettings()) }
    LaunchedEffect(Unit) {
        if (Session.token != null) {
            try {
                val prefs = context.getSharedPreferences("chehre_prefs", Context.MODE_PRIVATE)
                if (!prefs.getBoolean("bazaar_link_attempted", false)) {
                    BazaarSignIn.getLastSignedInAccount(
                        context,
                        lifecycleOwner,
                        BazaarSignInCallback { response ->
                            prefs.edit().putBoolean("bazaar_link_attempted", true).apply()
                            val account = if (response.isSuccessful) response.data else null
                            if (account != null) {
                                scope.launch {
                                    try {
                                        Api.service.linkBazaar(
                                            BazaarLinkRequest(
                                                account.accountId,
                                                store = StoreConfig.STORE_ID,
                                            ),
                                        )
                                    } catch (_: Exception) {
                                        // ۴۰۹ یا خطای شبکه: دیگر تلاش نمی‌شود.
                                    }
                                }
                            }
                        },
                    )
                }
            } catch (_: Exception) {
            }
        }
        try {
            pubSettings = Api.service.publicSettings()
        } catch (_: Exception) {
        }
        try {
            val cfg = Api.service.appConfig()
            // نسخه‌ی نصب‌شده از PackageManager (به‌جای BuildConfig که
            // کامپایل جاوا می‌خواهد و Worker Daemon آن در این محیط بسته است).
            val installedVersionCode = try {
                val pkgInfo = context.packageManager.getPackageInfo(context.packageName, 0)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    pkgInfo.longVersionCode.toInt()
                } else {
                    @Suppress("DEPRECATION")
                    pkgInfo.versionCode
                }
            } catch (_: Exception) {
                0
            }
            // v19 (0): فلِیور مایکت مقدار جدای خودش را می‌خواند؛
            // بازار دقیقاً همان min_app_version_code قبلی.
            val minVersion = if (StoreConfig.STORE_ID == "myket") {
                cfg.min_app_version_code_myket
            } else {
                cfg.min_app_version_code
            }
            if (minVersion > installedVersionCode) {
                showUpdateDialog = true
            }
        } catch (_: Exception) {
            // خطا در خواندن تنظیمات یعنی هیچ اعلانی (fail-open).
        }
        // v19 (9): BazaarUpdater — فقط فلِیور بازار، روی دیالوگِ
        // نرمِ موجود سوار می‌شود؛ گیت نسخه‌ی حداقلی سرور دست نمی‌خورد.
        if (StoreConfig.STORE_ID == "bazaar") {
            try {
                BazaarUpdater.getNewVersionState(
                    context,
                    object : OnNewVersionStateResult {
                        override fun onResult(result: com.farsitel.bazaar.updater.NewVersionStateResult) {
                            when (result.getState()) {
                                NewVersionState.NEW_VERSION_AVAILABLE -> {
                                    showUpdateDialog = true
                                    updateViaBazaarUpdater = true
                                }
                                NewVersionState.NEW_VERSION_DOWNLOADED -> {
                                    // نصبِ نسخه‌ی دانلودشده فقط در پیش‌زمینه
                                    // ممکن است؛ این‌جا در ترکیبِ فعال هستیم.
                                    try {
                                        BazaarUpdater.installDownloadedUpdate(
                                            context,
                                            object : OnInstallDownloadedUpdateResult {
                                                override fun onResult(
                                                    result: com.farsitel.bazaar.updater.InstallDownloadedUpdateResult,
                                                ) {
                                                }
                                            },
                                        )
                                    } catch (_: Exception) {
                                    }
                                }
                                else -> {
                                    // NO_NEW_VERSION → هیچ؛ UNKNOWN → بی‌صدا.
                                }
                            }
                        }
                    },
                )
            } catch (_: Exception) {
                // بازار نصب نیست یا خطا — fail-open، دیالوگ قدیمی سر جایش است.
            }
        }
    }
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                try {
                    val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                    notificationsEnabled = nm.areNotificationsEnabled()
                } catch (_: Exception) {
                    notificationsEnabled = true
                }
                // v19 (5): بازیابی خرید در هر بازگشت به اپ، نه فقط
                // موقع شروع — اگر کاربر بعد از پرداخت در بازار، اپ را
                // بسته بود، توکنِ ذخیره‌شده و خریدهای owned این‌جا
                // وریفای می‌شوند. بی‌صدا و fail-open: خطا فقط لاگ
                // می‌شود و در resume بعدی دوباره تلاش می‌شود.
                if (Session.token != null) {
                    scope.launch {
                        try {
                            Billing.retryPendingVerify(context)
                        } catch (e: Exception) {
                            Log.e("ChehreSaz", "retryPendingVerify failed", e)
                        }
                        try {
                            Billing.recoverPurchases(context)
                        } catch (e: Exception) {
                            Log.e("ChehreSaz", "recoverPurchases on resume failed", e)
                        }
                    }
                }
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    // جهت راست‌به‌چپ برای کل ترکیب: خانه اول (راست) و پروفایل آخر (چپ).
    CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
    AppTheme {
        if (showSplash) {
            SplashScreen(onSkip = { showSplash = false })
        } else {
        Scaffold(
            bottomBar = {
                if (showNav) {
                    // نوار پایین شناور و گرد، مثل اسکرین‌شات مرجع:
                    // باکس سفید جدا با سایه‌ی ملایم و pill برای تب انتخاب‌شده.
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 12.dp),
                    ) {
                        Card(
                            shape = RoundedCornerShape(28.dp),
                            colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                            elevation = CardDefaults.cardElevation(defaultElevation = 8.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 8.dp, vertical = 10.dp),
                                horizontalArrangement = Arrangement.SpaceEvenly,
                            ) {
                                NavTab(Icons.Rounded.Home, "خانه", route == Dest.HOME) { goToTab(Dest.HOME) }
                                // v20: تب «عکس سفارشی» جای تب جستجو؛
                                // جستجو از آیکون بالای خانه باز می‌شود.
                                // v23: آیکون لایه‌ای گزینه‌ی A تاییدشده
                                // (قاب عکس + چوب جادو/جرقه پایین‌راست)؛
                                // برچسب و رفتار تب دقیقاً مثل قبل است.
                                NavTab("عکس سفارشی", route == Dest.CUSTOM_PROMPT, { goToTab(Dest.CUSTOM_PROMPT) }) { tint ->
                                    CustomPromptTabIcon(tint)
                                }
                                NavTab(Icons.Rounded.PhotoLibrary, "نگارخانه", route == Dest.GALLERY) { GalleryReset.request(); goToTab(Dest.GALLERY) }
                                NavTab(Icons.Rounded.Image, "تصاویر من", route == Dest.MY_MEDIA || route == Dest.WORLDS) { MyMediaReset.request(); goToTab(Dest.MY_MEDIA) }
                                NavTab("پروفایل", route == Dest.PROFILE, { goToTab(Dest.PROFILE) }) { tint ->
                                    Box {
                                        Icon(Icons.Rounded.Person, contentDescription = null, tint = tint, modifier = Modifier.size(24.dp))
                                        if (unreadReplies > 0) {
                                            Box(
                                                modifier = Modifier.size(10.dp).align(Alignment.TopEnd)
                                                    .clip(CircleShape).background(Color.Red),
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
        ) { pad ->
            Box(modifier = Modifier.padding(pad)) {
            NavHost(
                navController = nav,
                startDestination = if (initialGenId > 0) "result/$initialGenId" else Dest.HOME,
                modifier = Modifier.fillMaxSize(),
                enterTransition = { fadeIn(animationSpec = tween(300)) },
                exitTransition = { fadeOut(animationSpec = tween(300)) },
                popEnterTransition = { fadeIn(animationSpec = tween(300)) },
                popExitTransition = { fadeOut(animationSpec = tween(300)) },
            ) {
                composable(Dest.HOME) {
                    HomeScreen(
                        onWorld = { worldId ->
                            nav.navigate("create_image/$worldId")
                        },
                        // v20: آیکون جستجوی بالای خانه مستقیم به
                        // صفحه‌ی جستجو می‌رود (بدون ضربه‌ی اضافه).
                        onSearch = { goToTab(Dest.SEARCH) },
                        // v24: نشان سکه/شیت خرید خانه برای کاربر
                        // واردنشده به ورود می‌رود.
                        onLogin = { nav.navigate(Dest.LOGIN) },
                    )
                }
                composable(Dest.CUSTOM_PROMPT) {
                    CustomPromptScreen(
                        onLogin = { nav.navigate(Dest.LOGIN) },
                        onDone = { genId ->
                            nav.navigate("result/$genId?fresh=true")
                        },
                    )
                }
                composable(Dest.SEARCH) {
                    SearchScreen(
                        onWorld = { worldId ->
                            nav.navigate("create_image/$worldId")
                        },
                        onGoHome = { navToTab(Dest.HOME) },
                    )
                }
                composable(Dest.GALLERY) {
                    GalleryScreen(
                        onGoHome = { navToTab(Dest.HOME) },
                        onWorld = { worldId ->
                            nav.navigate("create_image/$worldId")
                        },
                    )
                }
                composable(Dest.MY_MEDIA) {
                    MyMediaScreen(
                        onCreate = { nav.navigate(Dest.WORLDS) },
                        onWorld = { worldId ->
                            nav.navigate("create_image/$worldId")
                        },
                        onImage = { genId ->
                            nav.navigate("result/$genId")
                        },
                        onLogin = { nav.navigate(Dest.LOGIN) },
                        onGoHome = { navToTab(Dest.HOME) },
                    )
                }
                composable(Dest.PROFILE) {
                    ProfileScreen(
                        onLogin = { nav.navigate(Dest.LOGIN) },
                        onGoHome = { navToTab(Dest.HOME) },
                        onTickets = { nav.navigate(Dest.TICKETS) },
                    )
                }
                // v18 (2): تیکت‌ها.
                composable(Dest.TICKETS) {
                    TicketsListScreen(
                        onBack = { if (!nav.popBackStack()) nav.navigate(Dest.HOME) },
                        onTicket = { ticketId ->
                            nav.navigate("ticket/$ticketId")
                        },
                        onNew = { nav.navigate(Dest.TICKET_NEW) },
                    )
                }
                composable(
                    Dest.TICKET_DETAIL,
                    arguments = listOf(
                        navArgument("ticketId") { type = NavType.LongType },
                    ),
                ) { entry ->
                    val ticketId = entry.arguments?.getLong("ticketId") ?: 0L
                    TicketDetailScreen(
                        ticketId = ticketId,
                        onBack = { if (!nav.popBackStack()) nav.navigate(Dest.TICKETS) },
                    )
                }
                composable(Dest.TICKET_NEW) {
                    NewTicketScreen(
                        onBack = { if (!nav.popBackStack()) nav.navigate(Dest.TICKETS) },
                        onCreated = { ticketId ->
                            nav.navigate("ticket/$ticketId") {
                                popUpTo(Dest.TICKETS) { inclusive = false }
                            }
                        },
                    )
                }
                composable(Dest.WORLDS) {
                    WorldsScreen(
                        onWorld = { worldId ->
                            nav.navigate("create_image/$worldId")
                        },
                    )
                }
                composable(Dest.CREATE_IMAGE) { entry ->
                    val worldId =
                        entry.arguments?.getString("worldId")?.toLongOrNull() ?: 0L
                    CreateImageScreen(
                        worldId = worldId,
                        onBack = { if (!nav.popBackStack()) nav.navigate(Dest.HOME) },
                        onLogin = { nav.navigate(Dest.LOGIN) },
                        onDone = { genId ->
                            nav.navigate("result/$genId?fresh=true")
                        },
                    )
                }
                composable(
                    Dest.RESULT,
                    arguments = listOf(
                        navArgument("genId") { type = NavType.LongType },
                        navArgument("fresh") { type = NavType.BoolType; defaultValue = false },
                    ),
                ) { entry ->
                    val genId = entry.arguments?.getLong("genId") ?: 0L
                    val fresh = entry.arguments?.getBoolean("fresh") ?: false
                    // سوایپ فقط برای صفحه‌ای که از «تصاویر من» آمده باشد؛
                    // صفحه‌ی تازه‌ساخته‌شده (fresh) و هر مسیر دیگری تک‌عکس‌اند.
                    val swipeIds =
                        if (!fresh && ResultSwipeContext.ids.contains(genId)) ResultSwipeContext.ids else null
                    ResultScreen(
                        genId = genId,
                        fresh = fresh,
                        swipeIds = swipeIds,
                        onBack = {
                            if (!nav.popBackStack()) nav.navigate(Dest.HOME)
                        },
                        onLogin = { nav.navigate(Dest.LOGIN) },
                        // v18 (4): بازسازی → صفحه‌ی ساخت همان دنیا.
                        onRegenerate = { worldId ->
                            nav.navigate("create_image/$worldId")
                        },
                    )
                }
                composable(Dest.LOGIN) {
                    LoginScreen(onDone = {
                        nav.navigate(Dest.HOME) {
                            popUpTo(nav.graph.startDestinationId) { inclusive = true }
                        }
                    })
                }
            }
            // v23: دکمه‌ی شناور «در حال ساخت عکس...» — بالای نوار
            // پایین و روی همه‌ی صفحه‌ها (جز ورود/نتیجه/اسپلش که نوار
            // پایین هم ندارند). فقط خود دکمه لمس می‌گیرد و بقیه‌ی
            // صفحه آزاد است. در جریان → «تصاویر من»؛ آماده → همان
            // عکس؛ ناموفق → پیام کوتاه و بستن با ضربه.
            val gs = genState
            if (gs != null && showNav) {
                Card(
                    shape = RoundedCornerShape(50),
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF1E293B)),
                    elevation = CardDefaults.cardElevation(defaultElevation = 8.dp),
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .padding(bottom = 12.dp)
                        .clickable {
                            when (gs) {
                                is GenerationTracker.State.Running -> {
                                    MyMediaReset.request()
                                    goToTab(Dest.MY_MEDIA)
                                }
                                is GenerationTracker.State.Done -> {
                                    GenerationTracker.dismiss()
                                    nav.navigate("result/${gs.genId}")
                                }
                                is GenerationTracker.State.Failed ->
                                    GenerationTracker.dismiss()
                            }
                        },
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        modifier = Modifier.padding(horizontal = 18.dp, vertical = 12.dp),
                    ) {
                        when (gs) {
                            is GenerationTracker.State.Running ->
                                CircularProgressIndicator(
                                    color = Color.White,
                                    strokeWidth = 2.dp,
                                    modifier = Modifier.size(18.dp),
                                )
                            is GenerationTracker.State.Done ->
                                Icon(
                                    Icons.Rounded.CheckCircle,
                                    contentDescription = null,
                                    tint = Color(0xFF4ADE80),
                                    modifier = Modifier.size(20.dp),
                                )
                            is GenerationTracker.State.Failed ->
                                Icon(
                                    Icons.Rounded.ErrorOutline,
                                    contentDescription = null,
                                    tint = Color(0xFFF87171),
                                    modifier = Modifier.size(20.dp),
                                )
                        }
                        Text(
                            when (gs) {
                                is GenerationTracker.State.Running -> "در حال ساخت عکس..."
                                is GenerationTracker.State.Done -> "عکست آماده شد"
                                is GenerationTracker.State.Failed -> "ساخت عکس ناموفق بود"
                            },
                            color = Color.White,
                            fontWeight = FontWeight.Bold,
                            fontSize = 14.sp,
                        )
                    }
                }
            }
            // v16: بنر خطای بازیابی خرید ناتمام — تا وقتی کاربر
            // نبندد می‌ماند؛ بستن فقط برای همین اجراست.
            if (recoveryError != null) {
                Card(
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF7F1D1D)),
                    shape = RoundedCornerShape(16.dp),
                    elevation = CardDefaults.cardElevation(defaultElevation = 8.dp),
                    modifier = Modifier.align(Alignment.TopCenter).fillMaxWidth().padding(16.dp),
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                    ) {
                        Text(
                            recoveryError!!,
                            color = Color.White,
                            fontWeight = FontWeight.Bold,
                            fontSize = 14.sp,
                            modifier = Modifier.weight(1f),
                        )
                        IconButton(onClick = { recoveryError = null }) {
                            Icon(Icons.Rounded.Close, contentDescription = null, tint = Color.White)
                        }
                    }
                }
            }
            // بنر اعلان (نسخه‌ی ۱۲): فقط وقتی اعلان‌ها خاموش‌اند و در
            // همین اجرا بسته نشده باشد؛ روی صفحه شناور می‌نشیند.
            if (!notificationsEnabled && !notifBannerDismissed) {
                Card(
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF1E293B)),
                    shape = RoundedCornerShape(16.dp),
                    elevation = CardDefaults.cardElevation(defaultElevation = 8.dp),
                    modifier = Modifier.align(Alignment.TopCenter).fillMaxWidth().padding(16.dp),
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                    ) {
                        Icon(
                            Icons.Rounded.NotificationsOff,
                            contentDescription = null,
                            tint = Color.White,
                            modifier = Modifier.size(28.dp),
                        )
                        Spacer(modifier = Modifier.width(12.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                "اعلان‌ها خاموش است",
                                color = Color.White,
                                fontWeight = FontWeight.Bold,
                                fontSize = 15.sp,
                            )
                            Text(
                                "وقتی تصویرت آماده شد با اعلان خبرت می‌کنیم؛ برای دریافت اعلان، دسترسی را روشن کن.",
                                color = Color.White.copy(alpha = 0.85f),
                                fontSize = 13.sp,
                                modifier = Modifier.padding(top = 2.dp),
                            )
                        }
                        TextButton(onClick = {
                            try {
                                val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
                                    putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                                }
                                context.startActivity(intent)
                            } catch (_: Exception) {
                            }
                        }) {
                            Text("تنظیمات", color = Color.White, fontWeight = FontWeight.Bold)
                        }
                        IconButton(onClick = { notifBannerDismissed = true }) {
                            Icon(Icons.Rounded.Close, contentDescription = null, tint = Color.White)
                        }
                    }
                }
            }
            // v13: اعلان نرم به‌روزرسانی — فقط هشدار است؛ «بعداً» کاربر
            // را ادامه می‌دهد و نسخه‌ی قدیمی مسدود نمی‌شود.
            if (showUpdateDialog) {
                AlertDialog(
                    onDismissRequest = { showUpdateDialog = false },
                    title = { Text("نسخه‌ی جدید موجود است", fontWeight = FontWeight.Bold) },
                    // v17 (S2): نام استور همین فلِیور.
                    text = { Text("نسخه‌ی جدید چهره‌ساز در " + if (StoreConfig.STORE_ID == "myket") "مایکت" else "کافه‌بازار" + " منتشر شده است؛ برای تجربه‌ی بهتر، اپ را به‌روز کن.") },
                    confirmButton = {
                        Button(onClick = {
                            showUpdateDialog = false
                            if (StoreConfig.STORE_ID == "myket") {
                                // v17 (S2): مایکت → لینک مایکت از تنظیمات (یا خودکار).
                                val url = pubSettings.myket_url.ifBlank { "https://myket.ir/app/${context.packageName}" }
                                try {
                                    context.startActivity(
                                        Intent(
                                            Intent.ACTION_VIEW,
                                            Uri.parse(url),
                                        ),
                                    )
                                } catch (_: Exception) {
                                }
                            } else {
                                // v19 (9): اگر BazaarUpdater نسخه‌ی جدید
                                // دیده باشد، به‌روزرسانی درون‌برنامه‌ای؛
                                // اگر SDK خطا داد، همان intent قدیمی.
                                var updated = false
                                if (updateViaBazaarUpdater) {
                                    try {
                                        BazaarUpdater.updateApplication(context)
                                        updated = true
                                    } catch (_: Exception) {
                                        updated = false
                                    }
                                }
                                if (!updated) {
                                    try {
                                        context.startActivity(
                                            Intent(
                                                Intent.ACTION_VIEW,
                                                Uri.parse("bazaar://details?id=${context.packageName}"),
                                            ),
                                        )
                                    } catch (_: Exception) {
                                        try {
                                            context.startActivity(
                                                Intent(
                                                    Intent.ACTION_VIEW,
                                                    Uri.parse("https://cafebazaar.ir/app/${context.packageName}"),
                                                ),
                                            )
                                        } catch (_: Exception) {
                                        }
                                    }
                                }
                            }
                        }) {
                            Text("به‌روزرسانی")
                        }
                    },
                    dismissButton = {
                        TextButton(onClick = { showUpdateDialog = false }) {
                            Text("بعداً")
                        }
                    },
                )
            }
            }
        }
        }
    }
    }
}

@Composable
private fun NavTab(icon: ImageVector, label: String, selected: Boolean, onClick: () -> Unit) {
    NavTab(label, selected, onClick) { tint ->
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(24.dp))
    }
}

/** v23: همان تب، با آیکون سفارشی (لایه‌ای) به‌جای یک ImageVector. */
@Composable
private fun NavTab(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    icon: @Composable (Color) -> Unit,
) {
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = Modifier.clickable { onClick() },
    ) {
        Box(
            modifier = Modifier
                .clip(CircleShape)
                .background(if (selected) Color(0xFFE8EEFF) else Color.Transparent)
                .padding(horizontal = 16.dp, vertical = 6.dp),
            contentAlignment = Alignment.Center,
        ) {
            icon(if (selected) Color(0xFF2E5BFF) else themed(Color.Gray, Color(0xFFAAB4C4)))
        }
        Text(
            label,
            fontSize = 12.sp,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
            color = if (selected) Color(0xFF2E5BFF) else themed(Color.Gray, Color(0xFFAAB4C4)),
        )
    }
}

/** v23: آیکون تب «عکس سفارشی» — گزینه‌ی A تاییدشده: قاب عکس
 *  (کوه و خورشید) با نشان جرقه‌ی جادویی در گوشه‌ی پایینِ سمت پایان
 *  (در چیدمان راست‌به‌چپ، پایین‌چپ دیده می‌شود؛ مثل پیش‌نمایش که
 *  چوب جادو گوشه‌ی پایین قاب است). اندازه‌ی کلی همان ۲۴ تب‌های دیگر. */
@Composable
private fun CustomPromptTabIcon(tint: Color) {
    Box(modifier = Modifier.size(24.dp)) {
        Icon(
            Icons.Rounded.Image,
            contentDescription = null,
            tint = tint,
            modifier = Modifier.size(21.dp).align(Alignment.TopStart),
        )
        Icon(
            Icons.Rounded.AutoAwesome,
            contentDescription = null,
            tint = tint,
            modifier = Modifier.size(14.dp).align(Alignment.BottomEnd),
        )
    }
}
