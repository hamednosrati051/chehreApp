package ir.inourai.newapp.ui.screens
import ir.inourai.newapp.ui.theme.themed

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import android.content.Context
import ir.inourai.newapp.readCrashLog
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.BugReport
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.DarkMode
import androidx.compose.material.icons.rounded.Email
import androidx.compose.material.icons.rounded.HelpOutline
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.KeyboardArrowLeft
import androidx.compose.material.icons.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.Phone
import androidx.compose.material.icons.rounded.Receipt
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import ir.inourai.newapp.billing.StoreConfig
import ir.inourai.newapp.data.Api
import ir.inourai.newapp.data.Balance
import ir.inourai.newapp.data.BalanceStore
import ir.inourai.newapp.data.MyReport
import ir.inourai.newapp.data.PaymentItem
import ir.inourai.newapp.data.PublicSettings
import ir.inourai.newapp.data.Session
import kotlinx.coroutines.launch

private val ScreenBg = Color(0xFFF4F5FB)
private val RoyalBlue = Color(0xFF2E5BFF)
private val IconBg = Color(0xFFE8EEFF)
private val GoldText = Color(0xFF8A5A00)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ProfileScreen(
    onLogin: () -> Unit,
    onGoHome: () -> Unit,
    // v18 (2): تیکت‌ها.
    onTickets: () -> Unit = {},
) {
    val context = LocalContext.current
    var balance by remember { mutableStateOf<Balance?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }
    var payments by remember { mutableStateOf<List<PaymentItem>>(emptyList()) }
    var showPacks by remember { mutableStateOf(false) }
    var showAccount by remember { mutableStateOf(false) }
    var showPayments by remember { mutableStateOf(false) }
    var myReports by remember { mutableStateOf<List<MyReport>>(emptyList()) }
    var showReports by remember { mutableStateOf(false) }
    var maskedMobile by remember { mutableStateOf<String?>(null) }
    var pubSettings by remember { mutableStateOf(PublicSettings()) }
    var dialog by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val loggedIn = Session.token != null
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val paymentsSheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    LaunchedEffect(Unit) {
        pubSettings = try { Api.service.publicSettings() } catch (_: Exception) { PublicSettings() }
    }

    // سابقه‌ی پرداخت: بازیابی دستی حذف شد؛ خرید ناتمام موقع شروع اپ
    // خودکار بازیابی می‌شود و اینجا فقط تاریخچه‌ی پرداخت‌ها دیده می‌شود.
    LaunchedEffect(loggedIn) {
        if (loggedIn) {
            payments = try {
                Api.service.myPurchases()
            } catch (_: Exception) {
                emptyList()
            }
            myReports = try { Api.service.myReports().items } catch (_: Exception) { emptyList() }
        }
    }

    fun refreshBalance() {
        scope.launch {
            try {
                val fresh = Api.service.balance()
                balance = fresh
                // v21 (4): خواندنِ موفق هم در حالتِ مشترک ثبت می‌شود تا
                // بعد از خرج‌کردن هم عدد با سرور همگام بماند؛ خطا چیزی
                // نمی‌نویسد تا عددِ خوبِ قبلی خراب نشود.
                BalanceStore.updateCoins(fresh.coins)
            } catch (_: Exception) {
                balance = null
            }
        }
    }

    fun refreshPayments() {
        scope.launch {
            if (Session.token != null) {
                payments = try {
                    Api.service.myPurchases()
                } catch (_: Exception) {
                    emptyList()
                }
            }
        }
    }

    // رفرش با کشیدن پایین، همان پروفایل را تازه می‌کند (موجودی، سابقه‌ی
    // پرداخت و موبایل ماسک‌شده) و هرگز به خانه برنمی‌گردد.
    fun refreshProfile() {
        refreshBalance()
        refreshPayments()
        scope.launch {
            if (Session.token != null) {
                try {
                    maskedMobile = Api.service.me().mobile_masked
                } catch (_: Exception) {
                }
            }
        }
    }

    LaunchedEffect(loggedIn) {
        if (loggedIn) {
            refreshBalance()
            scope.launch {
                try {
                    maskedMobile = Api.service.me().mobile_masked
                } catch (_: Exception) {
                }
            }
        }
    }

    // موجودی و سابقه‌ی پرداخت در هر بار ورود به پروفایل (و بازگشت به اپ)
    // تازه شوند؛ وگرنه تغییر سروریِ موجودی و سابقه کهنه می‌ماند.
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME && Session.token != null) {
                refreshProfile()
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    // v21 (4): این سیگنال دیگر مکانیزمِ اصلی نیست — فقط تورِ اطمینان
    // برای رسیدن به پروفایل از هر راهی (تب یا دکمه‌ی برگشت). مکانیزمِ
    // اصلی: عدد سکه همان لحظه‌ی موفقیت وریفای در BalanceStore نوشته
    // می‌شود و همین صفحه آن را نشان می‌دهد. سیگنال را MainActivity
    // وقتی مقصدِ جاری پروفایل می‌شود می‌فرستد (قبلاً ضربه‌ی تب بود —
    // در تستِ زنده ثابت شد که به آن نمی‌شود تکیه کرد). tick صفر یعنی
    // ورود اول (همان خواندنِ LaunchedEffect(loggedIn) کافی است).
    val profileTick = ProfileRefresh.tick
    LaunchedEffect(profileTick) {
        if (profileTick > 0 && loggedIn) {
            refreshProfile()
        }
    }

    PullRefreshLayout(onRefresh = { RefreshBus.refresh(); refreshProfile() }) {
    LazyColumn(
        modifier = Modifier.fillMaxSize().background(themed(ScreenBg, Color(0xFF0F172A))).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // کارت آبی سکه — مثل طرح مرجع.
        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = RoyalBlue),
                shape = RoundedCornerShape(28.dp),
                elevation = CardDefaults.cardElevation(defaultElevation = 6.dp),
            ) {
                Column(modifier = Modifier.padding(20.dp)) {
                    Text("سکه", color = Color.White, fontSize = 15.sp)
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        "${BalanceStore.coins ?: balance?.coins ?: 0}",
                        color = Color.White,
                        fontWeight = FontWeight.Bold,
                        fontSize = 30.sp,
                    )
                    if ((balance?.free_image ?: 0) > 0) {
                        Text(
                            "عکس رایگان باقی‌مانده: ${balance!!.free_image}",
                            color = Color.White,
                            fontSize = 14.sp,
                            modifier = Modifier.padding(top = 4.dp),
                        )
                    }
                    Spacer(modifier = Modifier.height(12.dp))
                    // مثل رقیب: با سکه، «معادل تولید N تصویر»؛ بدون سکه،
                    // دعوت به اضافه‌کردن.
                    // v21 (4): عدد سکه از حالتِ مشترک می‌آید (خریدِ موفق
                    // همان لحظه‌ی وریفای آن را نوشته)؛ اگر هنوز چیزی ثبت
                    // نشده، موجودیِ محلیِ همین صفحه.
                    val coins = BalanceStore.coins ?: balance?.coins ?: 0
                    Text(
                        if (coins >= 10) "معادل تولید ${coins / 10} تصویر"
                        else "برای ساخت تصویر جدید سکه اضافه کن.",
                        color = Color.White,
                        fontSize = 15.sp,
                    )
                    Spacer(modifier = Modifier.height(16.dp))
                    Button(
                        onClick = { showPacks = true },
                        modifier = Modifier.fillMaxWidth(),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = themed(Color.White, Color(0xFF1E293B)),
                            contentColor = RoyalBlue,
                        ),
                        shape = RoundedCornerShape(50),
                    ) {
                        Icon(Icons.Rounded.Add, contentDescription = null)
                        Spacer(modifier = Modifier.width(4.dp))
                        Text("افزایش سکه", fontWeight = FontWeight.Bold, fontSize = 17.sp)
                    }
                }
            }
        }

        item { SectionLabel("حساب کاربری") }
        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                shape = RoundedCornerShape(28.dp),
                elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
            ) {
                if (!loggedIn) {
                    LinkRow(
                        icon = Icons.Rounded.Person,
                        title = "ورود / ساخت حساب",
                        subtitle = if (pubSettings.entry_gift_enabled != "0" && !pubSettings.entry_gift_enabled.equals("false", ignoreCase = true)) "با اولین ورود، ۱ تصویر هدیه بگیر" else "با شماره موبایل وارد شو",
                        onClick = onLogin,
                    )
                } else {
                    LinkRow(
                        icon = Icons.Rounded.Phone,
                        title = maskedMobile ?: "حساب شما",
                        titleDirection = if (maskedMobile != null) TextDirection.Ltr else null,
                        onClick = { showAccount = true },
                    )
                }
            }
        }
        if (loggedIn) {
            item {
                Card(
                    colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                    shape = RoundedCornerShape(28.dp),
                    elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
                ) {
                    LinkRow(
                        icon = Icons.Rounded.Receipt,
                        title = "سابقه پرداخت",
                        iconBg = Color(0xFFE6F4EA), iconTint = Color(0xFF1B7A3D),
                        onClick = { refreshPayments(); showPayments = true },
                    )
                }
            }
            // v18 (2): تیکت‌ها.
            item {
                Card(
                    colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                    shape = RoundedCornerShape(28.dp),
                    elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
                ) {
                    LinkRow(
                        icon = Icons.Rounded.Email,
                        title = "تیکت‌ها",
                        subtitle = "پیام به پشتیبانی و پیگیری تیکت‌ها",
                        iconBg = Color(0xFFE8EEFF), iconTint = RoyalBlue,
                        onClick = onTickets,
                    )
                }
            }
        }

            // v23: گزارش‌های من + پاسخ ادمین.
            if (loggedIn) {
                item {
                    Card(
                        colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                        shape = RoundedCornerShape(28.dp),
                        elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
                    ) {
                        LinkRow(
                            icon = Icons.Rounded.BugReport,
                            title = "گزارش‌های من",
                            subtitle = if (myReports.any { it.unread }) "پاسخ جدید داری" else "گزارش عکس و پاسخ پشتیبانی",
                            iconBg = Color(0xFFFFE8E8), iconTint = Color(0xFFC62828),
                            onClick = {
                                showReports = true
                                scope.launch {
                                    myReports = try { Api.service.myReports().items } catch (_: Exception) { myReports }
                                    try { Api.service.myReportsRead() } catch (_: Exception) {}
                                }
                            },
                        )
                    }
                }
            }

        // v18 (8): تم تاریک دستی — سوییچ همین‌جا ذخیره می‌شود
        // (Session.darkTheme، کلید "dark_theme"؛ پیش‌فرض روشن) و کل
        // اپ بی‌درنگ بازترکیب می‌شود.
        item { SectionLabel("ظاهر") }
        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                shape = RoundedCornerShape(28.dp),
                elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(
                        modifier = Modifier
                            .size(44.dp)
                            .clip(CircleShape)
                            .background(IconBg),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(Icons.Rounded.DarkMode, contentDescription = null, tint = RoyalBlue)
                    }
                    Spacer(modifier = Modifier.width(12.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            "تم تاریک",
                            fontWeight = FontWeight.Bold,
                            fontSize = 16.sp,
                        )
                        Text("پس‌زمینه‌ی تیره برای شب", color = themed(Color.Gray, Color(0xFFAAB4C4)), fontSize = 14.sp)
                    }
                    Switch(
                        checked = Session.darkThemeState.value,
                        onCheckedChange = { Session.darkTheme = it },
                    )
                }
            }
        }

        item { SectionLabel("پشتیبانی و لینک‌ها") }
        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                shape = RoundedCornerShape(28.dp),
                elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
            ) {
                Column {
                    LinkRow(
                        icon = Icons.Rounded.HelpOutline,
                        title = "پشتیبانی",
                        iconBg = Color(0xFFE6F7EC), iconTint = Color(0xFF1B7A3D),
                        onClick = { dialog = "support" },
                    )
                    HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                    LinkRow(
                        icon = Icons.Rounded.BugReport,
                        title = "گزارش خطا",
                        iconBg = Color(0xFFFDE8E8), iconTint = Color(0xFFC0392B),
                        onClick = { dialog = "bug" },
                    )
                    HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                    LinkRow(
                        icon = Icons.Rounded.Star,
                        // v17 (S2): نام استور همین فلِیور.
                        title = if (StoreConfig.STORE_ID == "myket") "امتیاز به چهره‌ساز در مایکت" else "امتیاز به چهره‌ساز در بازار",
                        iconBg = Color(0xFFFFF3D6), iconTint = Color(0xFFB77900),
                        external = true,
                        onClick = {
                            // v17 (S2): مایکت → لینک مایکت از تنظیمات (یا خودکار).
                            val url = if (StoreConfig.STORE_ID == "myket") {
                                pubSettings.myket_url.ifBlank { "https://myket.ir/app/" + context.packageName }
                            } else {
                                pubSettings.bazaar_url.ifBlank { "https://cafebazaar.ir/app/" + context.packageName }
                            }
                            context.startActivity(
                                Intent(Intent.ACTION_VIEW, Uri.parse(url)),
                            )
                        },
                    )
                    HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                    LinkRow(
                        icon = Icons.Rounded.Info,
                        title = "درباره ما",
                        iconBg = Color(0xFFE6F4F1), iconTint = Color(0xFF0E7C6B),
                        onClick = { dialog = "about" },
                    )
                    HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                    LinkRow(
                        icon = Icons.Rounded.Shield,
                        title = "قوانین و حریم خصوصی",
                        iconBg = Color(0xFFEDE9FE), iconTint = Color(0xFF5B4DBC),
                        onClick = { dialog = "rules" },
                    )
                }
            }
        }
        notice?.let {
            // خطای فنی سرویس بازار (bazaar billing service not available)
            // دیگر پایین پروفایل نشان داده نمی‌شود.
            if (!it.contains("billing service", ignoreCase = true)) {
                item { Text(it) }
            }
        }
        // v25: نسخه‌ی اپ پایینِ پایینِ پروفایل (مثل ریلینو) — از
        // PackageManager خوانده می‌شود تا همیشه با بیلد نصب‌شده یکی
        // باشد (نسخه ۲.۳ / ۲۵)؛ خواندنش شکست بخورد همین متن می‌ماند.
        item {
            val versionLabel = remember {
                try {
                    val info = context.packageManager.getPackageInfo(context.packageName, 0)
                    @Suppress("DEPRECATION")
                    val code = info.versionCode
                    val name = info.versionName ?: "2.3"
                    "نسخه ${toFaDigits(name)} / ${toFaDigits(code.toString())}"
                } catch (_: Exception) {
                    "نسخه ۲.۳ / ۲۵"
                }
            }
            Text(
                versionLabel,
                color = themed(Color.Gray, Color(0xFFAAB4C4)),
                fontSize = 12.sp,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
            )
        }
        // فاصله‌ی ۱۶ پیکسلی تهِ پروفایل تا جعبه‌ی پشتیبانی و لینک‌ها
        // به لبه‌ی پایین صفحه نچسبند.
        item { Spacer(modifier = Modifier.height(16.dp)) }
    }
    }

    // شیت جزئیات حساب (مثل رقیب): موبایل ماسک‌شده، عضویت، سکه، خروج.
    if (showAccount) {
        ModalBottomSheet(
            onDismissRequest = { showAccount = false },
            sheetState = sheetState,
        ) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text("حساب کاربری", fontWeight = FontWeight.Bold, fontSize = 19.sp)
                Text("جزئیات حسابت", color = themed(Color.Gray, Color(0xFFAAB4C4)), fontSize = 15.sp)
                Spacer(modifier = Modifier.height(16.dp))
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text("شماره موبایل", color = themed(Color.Gray, Color(0xFFAAB4C4)))
                    Text(
                        maskedMobile ?: "—",
                        fontWeight = FontWeight.Bold,
                        style = TextStyle(textDirection = TextDirection.Ltr),
                        textAlign = TextAlign.End,
                    )
                }
                HorizontalDivider()
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text("سکه", color = themed(Color.Gray, Color(0xFFAAB4C4)))
                    Text("${BalanceStore.coins ?: balance?.coins ?: 0}", fontWeight = FontWeight.Bold)
                }
                Spacer(modifier = Modifier.height(16.dp))
                OutlinedButton(
                    onClick = {
                        showAccount = false
                        Session.logout()
                        onLogin()
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("خروج")
                }
                Spacer(modifier = Modifier.height(16.dp))
            }
        }
    }

    if (showPacks) {
        PacksSheet(
            onDismiss = { showPacks = false },
            onPurchased = { refreshProfile(); notice = "سکه‌ها اضافه شد" },
            onError = { notice = it },
            onLogin = onLogin,
            onGift = { g -> if (g > 0) notice = "$g سکه هدیه به حسابت اضافه شد" },
        )
    }

    if (showReports) {
        AlertDialog(
            onDismissRequest = { showReports = false },
            title = { Text("گزارش‌های من") },
            text = {
                if (myReports.isEmpty()) {
                    Text("گزارشی ثبت نکردی.")
                } else {
                    LazyColumn(
                        modifier = Modifier.fillMaxWidth().heightIn(max = 420.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        items(myReports) { rep ->
                            Card(
                                shape = RoundedCornerShape(14.dp),
                                colors = CardDefaults.cardColors(
                                    containerColor = themed(Color(0xFFF7F8FC), Color(0xFF243247)),
                                ),
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Column(modifier = Modifier.padding(12.dp)) {
                                    Text(
                                        rep.reason?.takeIf { it.isNotBlank() } ?: "گزارش عکس",
                                        fontWeight = FontWeight.Bold,
                                        fontSize = 13.sp,
                                    )
                                    Spacer(modifier = Modifier.height(6.dp))
                                    if (!rep.admin_reply.isNullOrBlank()) {
                                        Text("پاسخ پشتیبانی:", fontWeight = FontWeight.Bold, fontSize = 12.sp, color = RoyalBlue)
                                        Text(rep.admin_reply, fontSize = 13.sp)
                                    } else {
                                        Text("در انتظار بررسی", fontSize = 12.sp, color = themed(Color.Gray, Color(0xFFAAB4C4)))
                                    }
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                Button(onClick = { showReports = false }) { Text("بستن") }
            },
        )
    }

    if (showPayments) {
        ModalBottomSheet(
            onDismissRequest = { showPayments = false },
            sheetState = paymentsSheetState,
        ) {
            Card(
                colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                shape = RoundedCornerShape(28.dp),
                elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text("سابقه پرداخت", fontWeight = FontWeight.Bold, fontSize = 19.sp)
                    Spacer(modifier = Modifier.height(12.dp))
                    if (payments.isEmpty()) {
                        Text("هنوز پرداختی ثبت نشده است.", color = themed(Color.Gray, Color(0xFFAAB4C4)))
                    } else {
                        // سقف ارتفاع تا وقتی پرداخت‌ها زیاد شدند، فهرست اسکرول بخورد
                        // (ستون اسکرولیِ بدون سقف، در باتم‌شیت تا تهِ صفحه کش می‌آمد و نمی‌چرخید).
                        LazyColumn(modifier = Modifier.fillMaxWidth().heightIn(max = 400.dp)) {
                            itemsIndexed(payments) { i, pay ->
                                if (i > 0) HorizontalDivider()
                                Row(
                                    modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Column {
                                        Text(pay.pack_name, fontWeight = FontWeight.Bold)
                                        Text("${pay.coins} سکه", color = themed(Color.Gray, Color(0xFFAAB4C4)), fontSize = 14.sp)
                                        Text(pay.created_at_fa ?: pay.created_at?.take(10) ?: "", color = themed(Color.Gray, Color(0xFFAAB4C4)), fontSize = 13.sp)
                                    }
                                    Column(horizontalAlignment = Alignment.End) {
                                        Text("${pay.amount_irr / 10} تومان", fontWeight = FontWeight.Bold)
                                        Text(
                                            if (pay.status == "pending") "در انتظار" else "پرداخت شد",
                                            color = if (pay.status == "pending") themed(Color(0xFFB7791F), Color(0xFFE8B84B)) else themed(Color(0xFF1B7A3D), Color(0xFF6FCE8F)),
                                            fontSize = 14.sp,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    when (dialog) {
        "about" -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text("درباره ما") },
            text = { Text(pubSettings.about_us.ifBlank { "چهره‌ساز — سلفی بده، یه چهره‌ی تازه بگیر." }) },
            confirmButton = {
                TextButton(onClick = { dialog = null }) { Text("باشه") }
            },
        )
        "support" -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text("پشتیبانی") },
            text = { Text(pubSettings.support_info.ifBlank { "پشتیبانی به‌زودی فعال می‌شود." }) },
            confirmButton = {
                TextButton(onClick = { dialog = null }) { Text("باشه") }
            },
        )
        "bug" -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text("گزارش خطا") },
            text = {
                val crash = readCrashLog(context)
                Column(modifier = Modifier.verticalScroll(rememberScrollState())) {
                    Text(pubSettings.bug_report_info.ifBlank { "برای گزارش خطا، متن خطا را همین‌جا بنویس و برای پشتیبانی بفرست." })
                    Spacer(modifier = Modifier.height(12.dp))
                    Text(
                        if (crash != null) "گزارش کرش اخیر (برای ارسال به پشتیبانی، «کپی گزارش» را بزن):\n$crash"
                        else "هنوز گزارش کرشی ثبت نشده است.",
                        fontSize = 13.sp,
                    )
                }
            },
            confirmButton = {
                val crash = readCrashLog(context)
                if (crash != null) {
                    TextButton(onClick = {
                        val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
                        cm.setPrimaryClip(android.content.ClipData.newPlainText("crash", crash))
                        notice = "گزارش کرش کپی شد"
                        dialog = null
                    }) { Text("کپی گزارش") }
                }
                TextButton(onClick = { dialog = null }) { Text("باشه") }
            },
        )
        "rules" -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text("قوانین و حریم خصوصی") },
            text = {
                Column(modifier = Modifier.verticalScroll(rememberScrollState())) {
                    Text(
                        pubSettings.rules_privacy.ifBlank {
                            "عکس‌های شما فقط برای ساخت تصویر ویرایش‌شده استفاده می‌شود " +
                                "و در حساب شما ذخیره می‌شود. سکه‌ها فقط داخل اپ مصرف می‌شوند."
                        },
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = { dialog = null }) { Text("باشه") }
            },
        )
        else -> Unit
    }
}

// v25: ارقام لاتین نسخه به فارسی برای نمایش پایین پروفایل.
private fun toFaDigits(text: String): String {
    val fa = "۰۱۲۳۴۵۶۷۸۹"
    return text.map { c -> if (c in '0'..'9') fa[c - '0'] else c }.joinToString("")
}

@Composable
private fun SectionLabel(text: String) {
    Text(
        text,
        color = themed(Color.Gray, Color(0xFFAAB4C4)),
        fontSize = 15.sp,
        modifier = Modifier.padding(top = 8.dp),
    )
}

@Composable
private fun LinkRow(
    icon: ImageVector,
    title: String,
    subtitle: String? = null,
    external: Boolean = false,
    titleDirection: TextDirection? = null,
    iconBg: Color = IconBg,
    iconTint: Color = RoyalBlue,
    onClick: (() -> Unit)?,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.clickable { onClick() } else Modifier)
            .padding(16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier
                .size(44.dp)
                .clip(CircleShape)
                .background(iconBg),
            contentAlignment = Alignment.Center,
        ) {
            Icon(icon, contentDescription = null, tint = iconTint)
        }
        Spacer(modifier = Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                title,
                fontWeight = FontWeight.Bold,
                fontSize = 16.sp,
                style = TextStyle(textDirection = titleDirection ?: TextDirection.Unspecified),
            )
            if (subtitle != null) {
                Text(subtitle, color = themed(Color.Gray, Color(0xFFAAB4C4)), fontSize = 14.sp)
            }
        }
        Icon(
            if (external) Icons.Rounded.OpenInNew else Icons.Rounded.KeyboardArrowLeft,
            contentDescription = null,
            tint = themed(Color.Gray, Color(0xFFAAB4C4)),
        )
    }
}
