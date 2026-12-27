package ir.inourai.newapp.ui.screens
import ir.inourai.newapp.ui.theme.themed

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Animation
import androidx.compose.material.icons.rounded.Apps
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Cake
import androidx.compose.material.icons.rounded.Castle
import androidx.compose.material.icons.rounded.Category
import androidx.compose.material.icons.rounded.Celebration
import androidx.compose.material.icons.rounded.ChildCare
import androidx.compose.material.icons.rounded.Eco
import androidx.compose.material.icons.rounded.Flag
import androidx.compose.material.icons.rounded.Girl
import androidx.compose.material.icons.rounded.Handyman
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Mosque
import androidx.compose.material.icons.rounded.Movie
import androidx.compose.material.icons.rounded.MonetizationOn
import androidx.compose.material.icons.rounded.MovieCreation
import androidx.compose.material.icons.rounded.Museum
import androidx.compose.material.icons.rounded.Palette
import androidx.compose.material.icons.rounded.Park
import androidx.compose.material.icons.rounded.Radio
import androidx.compose.material.icons.rounded.Redeem
import androidx.compose.material.icons.rounded.RocketLaunch
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.SportsEsports
import androidx.compose.material.icons.rounded.SportsSoccer
import androidx.compose.material.icons.rounded.TravelExplore
import androidx.compose.material.icons.rounded.Whatshot
import androidx.compose.material.icons.rounded.Work
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.DialogProperties
import coil.compose.AsyncImage
import com.adivery.sdk.Adivery
import com.adivery.sdk.AdiveryBannerAdView
import com.adivery.sdk.BannerSize
import ir.inourai.newapp.R
import ir.inourai.newapp.billing.StoreConfig
import ir.inourai.newapp.data.Announcement
import ir.inourai.newapp.data.Api
import ir.inourai.newapp.data.BalanceStore
import ir.inourai.newapp.data.Category
import ir.inourai.newapp.data.Favorites
import ir.inourai.newapp.data.PromoItem
import ir.inourai.newapp.data.PublicSettings
import ir.inourai.newapp.data.Session
import ir.inourai.newapp.data.Trend
import ir.inourai.newapp.data.WelcomePacket
import ir.inourai.newapp.data.World
import kotlinx.coroutines.launch

/** v19 (6): یک تبلیغِ اسلات ۱ (بنر نورا) — عنوان/متن/لینک بازار/لینک سایت/آدرس آیکون. */
private data class Slot1Ad(
    val title: String,
    val body: String,
    val bazaarUrl: String,
    val siteUrl: String,
    val iconUrl: String,
    val imageUrl: String = "",
)

/** v19 (6): Adivery.configure یک‌بار در هر پروسس و با همان APP_ID
 *  صدا زده می‌شود؛ APP_ID از تنظیمات سرور می‌آید، پس configure این‌جا
 *  (lazy، موقع ساخت اولین بنر) انجام می‌شود نه در onCreate. */
private object AdiveryInit {
    private var configuredAppId: String? = null

    fun ensure(context: Context, appId: String) {
        if (configuredAppId == appId) return
        try {
            val app = context.applicationContext as android.app.Application
            Adivery.configure(app, appId)
            configuredAppId = appId
        } catch (_: Exception) {
        }
    }
}

/** خانه، هم‌شکل اپ مرجع: سربرگ برند + چیپ دسته‌ها + ردیف ترندها
 *  (کاروسل با نقطه‌ها) + آواتارهای دایره‌ای + شبکه‌ی تازه‌ها. */
@Composable
fun HomeScreen(
    onWorld: (Long) -> Unit,
    onSearch: () -> Unit,
    // v24: شیت خرید نشان سکه برای کاربر واردنشده به ورود می‌رود.
    onLogin: () -> Unit = {},
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var worlds by remember { mutableStateOf<List<World>>(emptyList()) }
    var categories by remember { mutableStateOf<List<Category>>(emptyList()) }
    // اعلان‌های داخل اپ (endpoint عمومی؛ خطا یعنی هیچ بنری).
    var announcements by remember { mutableStateOf<List<Announcement>>(emptyList()) }
    // ردشده‌ها فقط برای همین نشست؛ هیچ persistenceای ندارد.
    var dismissedAnnouncements by remember { mutableStateOf<Set<Long>>(emptySet()) }
    // null یعنی هنوز خوانده نشده یا خواندنش ناموفق بوده (→ ترندهای پیش‌فرض).
    var trends by remember { mutableStateOf<List<Trend>?>(null) }
    // null یعنی «پیشنهادی» (دنیاهای featured).
    var selected by remember { mutableStateOf<Long?>(null) }
    // v23: شبکه‌ی تمام‌صفحه‌ی «همه دسته‌ها» باز است یا نه.
    var showAllCategories by remember { mutableStateOf(false) }
    val favIds by Favorites.ids

    // پاپ‌آپ هدیه‌ی ورود — برای هر ثبت‌نام جدید (بدون محدودیت یک بار در هر گوشی)،
    // و فقط وقتی هدیه روشن است.
    // v18 (5): مودال مقایسه‌ی رایگان/پولی (جفت باغ قاجار، دنیا ۲۰۴) با
    // مودال هدیه یکی شده؛ همان یک دکمه‌ی «شروع کن» و بس.
    // v18 (9): مودال پرومو — بعد از بسته‌شدن مودال هدیه، در همان باز شدن
    // اپ؛ اگر مودال هدیه‌ای در کار نباشد، مستقیم.
    var showGift by remember { mutableStateOf(false) }
    var showPromo by remember { mutableStateOf(false) }
    var promoPending by remember { mutableStateOf(false) }
    var promoTitle by remember { mutableStateOf("") }
    var promoBody by remember { mutableStateOf("") }
    var promoShowNumber by remember { mutableStateOf(0) }
    // v19 (6): اسلات‌های تبلیغاتی خانه — از همان publicSettings خوانده
    // می‌شوند؛ خالی یعنی اسلات رندر نمی‌شود (بدون placeholder).
    var slot1Ads by remember { mutableStateOf<List<Slot1Ad>>(emptyList()) }
    var slot2On by remember { mutableStateOf(false) }
    var slot2OnMyket by remember { mutableStateOf(false) }
    var slot2AppId by remember { mutableStateOf("") }
    var slot2PlacementId by remember { mutableStateOf("") }
    // اسلات ۲: در فلِیور بازار با تاُگل slot2_enabled، در فلِیور مایکت
    // با تاُگل جداگانه‌ی slot2_enabled_myket (پیش‌فرض خاموش)؛ هر دو
    // نیازمند هر دو شناسه‌ی ادیوری‌اند.
    val slot2OnForStore = if (StoreConfig.STORE_ID == "myket") slot2OnMyket else slot2On
    val slot2Visible = slot2OnForStore &&
        slot2AppId.isNotBlank() && slot2PlacementId.isNotBlank()
    // v24: پاکت هدیه + نشان سکه + پروموی یکپارچه.
    var welcomePacket by remember { mutableStateOf(Session.loginWelcomePacket) }
    var packetSettingEnabled by remember { mutableStateOf<Boolean?>(null) }
    var packetSettingCoins by remember { mutableStateOf<Int?>(null) }
    var packetSettingText by remember { mutableStateOf<String?>(null) }
    var promoItems by remember { mutableStateOf<List<PromoItem>>(emptyList()) }
    // promo_items در پاسخ بود و خالی نبود — وگرنه رفتار قدیمی slot1.
    var promoItemsFromServer by remember { mutableStateOf(false) }
    // جای تبلیغ‌ها زیر ترند چندم از ادمین (۱ تا ۵).
    var promoAfterTrend by remember { mutableStateOf(1) }
    var adiveryAfterTrend by remember { mutableStateOf(4) }
    var modalSamples by remember { mutableStateOf(false) }
    var modalPacket by remember { mutableStateOf(false) }
    var packetClaiming by remember { mutableStateOf(false) }
    var packetClaimedMessage by remember { mutableStateOf<String?>(null) }
    var packetClaimError by remember { mutableStateOf<String?>(null) }
    var showPacks by remember { mutableStateOf(false) }
    var homeMessage by remember { mutableStateOf<String?>(null) }
    // پاکت فقط وقتی eligible و گرفته‌نشده و فعال است (هم وضعیت کاربر
    // از auth/me و هم تنظیمات)؛ غیرفعال یعنی هیچ‌جا نمی‌آید و فعال
    // دوباره برای گرفته‌نشده برمی‌گردد (بدون انقضا).
    val packetShowable = Session.token != null &&
        welcomePacket?.let { it.eligible && !it.claimed && it.enabled } == true &&
        packetSettingEnabled != false

    // v24: اعمال تنظیمات عمومی روی حالت خانه (پاکت، پرومو، اسلات‌ها).
    fun applySettings(settings: PublicSettings?) {
        fun settingOn(v: String?): Boolean {
            return v != null && v != "0" && !v.equals("false", ignoreCase = true)
        }
        packetSettingEnabled = settings?.welcome_packet_enabled?.let { settingOn(it) }
        packetSettingCoins = settings?.welcome_packet_coins?.toIntOrNull()
        packetSettingText = settings?.welcome_packet_text
        val rawPromo = settings?.promo_items
        promoItemsFromServer = !rawPromo.isNullOrEmpty()
        promoItems = rawPromo.orEmpty()
            .filter { item ->
                if (StoreConfig.STORE_ID == "myket") {
                    item.enabled_myket != false
                } else {
                    item.enabled_bazaar != false
                }
            }
            .sortedBy { it.sort_order }
        val ads = mutableListOf<Slot1Ad>()
        fun addSlot1Ad(
            enabled: String?,
            title: String?,
            body: String?,
            bazaarUrl: String?,
            siteUrl: String?,
            iconUrl: String?,
            imageUrl: String? = null,
        ) {
            if (!settingOn(enabled)) return
            ads += Slot1Ad(
                title = title ?: "",
                body = body ?: "",
                bazaarUrl = bazaarUrl ?: "",
                siteUrl = siteUrl ?: "",
                iconUrl = iconUrl ?: "",
                imageUrl = imageUrl ?: "",
            )
        }
        // فعال‌سازی بنر ۱ و ۲ در مایکت جدا از بازار است.
        addSlot1Ad(
            if (StoreConfig.STORE_ID == "myket") settings?.slot1_ad1_enabled_myket else settings?.slot1_ad1_enabled,
            settings?.slot1_ad1_title,
            settings?.slot1_ad1_body,
            settings?.slot1_ad1_bazaar_url,
            settings?.slot1_ad1_site_url,
            settings?.slot1_ad1_icon_url,
        )
        addSlot1Ad(
            if (StoreConfig.STORE_ID == "myket") settings?.slot1_ad2_enabled_myket else settings?.slot1_ad2_enabled,
            settings?.slot1_ad2_title,
            settings?.slot1_ad2_body,
            settings?.slot1_ad2_bazaar_url,
            settings?.slot1_ad2_site_url,
            settings?.slot1_ad2_icon_url,
            settings?.slot1_ad2_image_url,
        )
        slot1Ads = ads
        slot2On = settingOn(settings?.slot2_enabled)
        slot2OnMyket = settingOn(settings?.slot2_enabled_myket)
        slot2AppId = settings?.slot2_adivery_app_id ?: ""
        slot2PlacementId = settings?.slot2_adivery_placement_id ?: ""
        promoAfterTrend = settings?.promo_items_after_trend
            ?.toIntOrNull()?.coerceIn(1, 5) ?: 1
        adiveryAfterTrend = settings?.adivery_after_trend
            ?.toIntOrNull()?.coerceIn(1, 5) ?: 4
    }

    // v24: موجودی و وضعیت پاکت از auth/me (و موجودی از coins/balance
    // اگر me عدد نداد)؛ خطا یعنی حالت قبلی می‌ماند.
    suspend fun refreshMe() {
        if (Session.token == null) return
        try {
            val me = Api.service.me()
            me.welcome_packet?.let { welcomePacket = it }
            val coins = me.balanceCoins ?: try {
                Api.service.balance().coins
            } catch (_: Exception) {
                null
            }
            coins?.let { BalanceStore.updateCoins(it) }
        } catch (_: Exception) {
        }
    }

    // v24: ضربه روی پاکت — claim صدا زده می‌شود و فقط بعد از موفقیت
    // سکه می‌نشیند؛ متن تنظیمات با تعداد سکه نشان داده می‌شود.
    fun claimPacket(fromModal: Boolean) {
        if (packetClaiming) return
        packetClaiming = true
        packetClaimError = null
        scope.launch {
            try {
                val resp = Api.service.claimWelcomePacket()
                val coins = when {
                    resp.coins > 0 -> resp.coins
                    (packetSettingCoins ?: 0) > 0 -> packetSettingCoins!!
                    else -> welcomePacket?.coins ?: 0
                }
                resp.balanceCoins?.let { BalanceStore.updateCoins(it) }
                    ?: BalanceStore.updateCoins((BalanceStore.coins ?: 0) + coins)
                welcomePacket = (welcomePacket ?: WelcomePacket(
                    eligible = true,
                    enabled = true,
                )).copy(claimed = true, coins = coins)
                val message = formatPacketMessage(
                    packetSettingText ?: welcomePacket?.text,
                    coins,
                )
                if (fromModal) {
                    packetClaimedMessage = message
                } else {
                    homeMessage = message
                }
            } catch (_: Exception) {
                // وضعیت واقعی را از me همگام کن (شاید قبلاً گرفته شده).
                refreshMe()
                val msg = "باز کردن پاکت ناموفق بود؛ دوباره تلاش کن"
                if (fromModal) packetClaimError = msg else homeMessage = msg
            } finally {
                packetClaiming = false
            }
        }
    }
    LaunchedEffect(Unit) {
        val settings = try {
            Api.service.publicSettings()
        } catch (_: Exception) {
            null
        }
        applySettings(settings)
        refreshMe()
        // v24: مودال اولین ورود چهارحالته — عکس هدیه و پاکت هر کدام
        // جدا روشن/خاموش‌اند: هر دو روشن = نمونه‌ها بالا + پاکت کوچک
        // پایین؛ عکس هدیه خاموش = فقط پاکت؛ پاکت خاموش = فقط
        // نمونه‌ها؛ هر دو خاموش = مودال نمی‌آید.
        if (Session.justRegistered) {
            Session.justRegistered = false
            val giftOn = settings?.let { s ->
                val v = s.entry_gift_enabled
                v != "0" && !v.equals("false", ignoreCase = true)
            } ?: Session.loginEntryGiftEnabled ?: false
            val packetOn = Session.token != null &&
                welcomePacket?.let { it.eligible && !it.claimed && it.enabled } == true &&
                packetSettingEnabled != false
            modalSamples = giftOn
            modalPacket = packetOn
            if (giftOn || packetOn) {
                showGift = true
            }
        }
        // پرومو: فقط وقتی روشن است و شماره‌ی نمایش سرور از شماره‌ای که
        // کاربر دیده بزرگ‌تر باشد؛ ویرایش متن با همان شماره دوباره نشان نمی‌دهد.
        val showNumber = settings?.promo_modal_show_number?.toIntOrNull() ?: 0
        val promoOn = settings?.promo_modal_enabled?.let { v ->
            v != "0" && !v.equals("false", ignoreCase = true)
        } ?: false
        if (promoOn && showNumber > Session.promoSeenShowNumber) {
            val title = settings?.promo_modal_title ?: ""
            val body = settings?.promo_modal_body ?: ""
            if (title.isNotBlank() || body.isNotBlank()) {
                promoTitle = title
                promoBody = body
                promoShowNumber = showNumber
                if (showGift) promoPending = true else showPromo = true
            }
        }
    }
    if (showGift) {
        val dismissGift: () -> Unit = {
            showGift = false
            // پرومو بلافاصله بعد از هدیه، در همان باز شدن اپ — هرگز هم‌زمان.
            if (promoPending) {
                promoPending = false
                showPromo = true
            }
        }
        Dialog(onDismissRequest = dismissGift) {
            Card(
                shape = RoundedCornerShape(28.dp),
                colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
            ) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(20.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    if (modalSamples) {
                    Text(
                        "۱ تصویر رایگان هدیه گرفتید!",
                        fontWeight = FontWeight.Bold,
                        fontSize = 18.sp,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        "همون عکس، دو کیفیت — ببین تفاوت رو:",
                        fontSize = 13.sp,
                        color = themed(Color.Gray, Color(0xFFAAB4C4)),
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(14.dp))
                    // جفت مقایسه (باغ قاجار، دنیا ۲۰۴): رایگان راست،
                    // پولی چپ با قاب طلایی — مثل موکاپ تاییدشده.
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        // رایگان (مدل ۷) — راست.
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            modifier = Modifier.weight(1f),
                        ) {
                            Box {
                                Image(
                                    painter = painterResource(R.drawable.modal_free),
                                    contentDescription = null,
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier.fillMaxWidth().aspectRatio(1f)
                                        .clip(RoundedCornerShape(14.dp)),
                                )
                                QualityChip(
                                    isFree = true,
                                    modifier = Modifier.align(Alignment.TopStart).padding(6.dp),
                                )
                            }
                            Spacer(modifier = Modifier.height(6.dp))
                            Text("مدل رایگان", fontSize = 12.sp, color = themed(Color.Gray, Color(0xFFAAB4C4)))
                        }
                        // پولی (مدل ۶) — چپ، قاب طلایی.
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            modifier = Modifier.weight(1f),
                        ) {
                            Box {
                                Image(
                                    painter = painterResource(R.drawable.modal_paid),
                                    contentDescription = null,
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier.fillMaxWidth().aspectRatio(1f)
                                        .clip(RoundedCornerShape(14.dp))
                                        .border(2.dp, Color(0xFFE8B84B), RoundedCornerShape(14.dp)),
                                )
                                QualityChip(
                                    isFree = false,
                                    modifier = Modifier.align(Alignment.TopStart).padding(6.dp),
                                )
                            }
                            Spacer(modifier = Modifier.height(6.dp))
                            Text("مدل پولی", fontSize = 12.sp, color = themed(Color.Gray, Color(0xFFAAB4C4)))
                        }
                    }
                    Spacer(modifier = Modifier.height(14.dp))
                    Text(
                        "با سکه، چهره و جزئیات قشنگ‌تر می‌شه",
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                        textAlign = TextAlign.Center,
                    )
                    }
                    // v24: پاکت هدیه — هر دو روشن یعنی پاکت کوچک زیر
                    // نمونه‌ها؛ فقط پاکت یعنی پاکت بزرگ وسط مودال.
                    // تا ضربه نزده سکه‌ای نیست؛ بعد از موفقیت متن
                    // تنظیمات با تعداد سکه همین‌جا می‌آید.
                    if (modalPacket) {
                        if (modalSamples) Spacer(modifier = Modifier.height(16.dp))
                        if (!modalSamples) {
                            Text(
                                "پاکت هدیه داری!",
                                fontWeight = FontWeight.Bold,
                                fontSize = 18.sp,
                                textAlign = TextAlign.Center,
                            )
                            Spacer(modifier = Modifier.height(16.dp))
                        }
                        val claimedMsg = packetClaimedMessage
                        if (claimedMsg != null) {
                            Text(
                                claimedMsg,
                                fontWeight = FontWeight.Bold,
                                fontSize = 15.sp,
                                color = themed(Color(0xFF1B7A3D), Color(0xFF6FCE8F)),
                                textAlign = TextAlign.Center,
                            )
                        } else {
                            WelcomePacketVisual(
                                size = if (modalSamples) 64.dp else 110.dp,
                                claiming = packetClaiming,
                            ) { claimPacket(fromModal = true) }
                            Spacer(modifier = Modifier.height(8.dp))
                            Text(
                                if (packetClaiming) "در حال باز کردن…" else "برای باز کردن پاکت ضربه بزن",
                                fontSize = 13.sp,
                                color = themed(Color.Gray, Color(0xFFAAB4C4)),
                                textAlign = TextAlign.Center,
                            )
                            packetClaimError?.let { err ->
                                Spacer(modifier = Modifier.height(6.dp))
                                Text(
                                    err,
                                    fontSize = 13.sp,
                                    color = themed(Color(0xFFB00020), Color(0xFFFF8A80)),
                                    textAlign = TextAlign.Center,
                                )
                            }
                        }
                    }
                    Spacer(modifier = Modifier.height(16.dp))
                    Button(
                        onClick = dismissGift,
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(50),
                    ) {
                        Text("شروع کن", fontWeight = FontWeight.Bold)
                    }
                }
            }
        }
    }
    // v18 (9): مودال پرومو — فقط بعد از هدیه (یا مستقیم، اگر هدیه‌ای
    // نباشد)؛ با بستن، شماره‌ی نمایش دیده‌شده ذخیره می‌شود.
    if (showPromo) {
        val dismissPromo: () -> Unit = {
            showPromo = false
            Session.promoSeenShowNumber = promoShowNumber
        }
        Dialog(onDismissRequest = dismissPromo) {
            Card(
                shape = RoundedCornerShape(28.dp),
                colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
            ) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(24.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    if (promoTitle.isNotBlank()) {
                        Text(
                            promoTitle,
                            fontWeight = FontWeight.Bold,
                            fontSize = 18.sp,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(modifier = Modifier.height(8.dp))
                    }
                    if (promoBody.isNotBlank()) {
                        Text(
                            promoBody,
                            fontSize = 14.sp,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(modifier = Modifier.height(20.dp))
                    }
                    Button(
                        onClick = dismissPromo,
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(50),
                    ) {
                        Text("باشه", fontWeight = FontWeight.Bold)
                    }
                }
            }
        }
    }
    // بارگذاری داده؛ با هر pull-to-refresh (RefreshBus.tick) دوباره خوانده می‌شود.
    val refreshTick = RefreshBus.tick
    LaunchedEffect(refreshTick) {
        try {
            worlds = Api.service.worlds()
        } catch (_: Exception) {
        }
        try {
            categories = Api.service.categories()
        } catch (_: Exception) {
        }
        try {
            trends = Api.service.trends()
        } catch (_: Exception) {
            trends = null
        }
        try {
            announcements = Api.service.announcements()
        } catch (_: Exception) {
        }
        // v24: رفرش دستی تنظیمات (پاکت/پرومو) و موجودی/پاکت کاربر را
        // هم تازه می‌کند — فعال‌شدن دوباره‌ی پاکت همین‌جا دیده می‌شود.
        if (refreshTick > 0) {
            try {
                applySettings(Api.service.publicSettings())
            } catch (_: Exception) {
            }
            refreshMe()
        }
        Favorites.refresh()
    }

    // ترندهای داینامیک از GET /trends (مرتب با sort_order)؛ اگر خواندنش
    // ناموفق باشد، ۴ ترند پیش‌فرض از روی فلگ‌های دنیا ساخته می‌شود تا
    // خانه هیچ‌وقت خالی نماند (رفتار قبلی حفظ می‌شود).
    val tarikhiId = categories.firstOrNull { it.slug == "tarikhi" }?.id
    val effectiveTrends: List<Trend> = trends?.sortedBy { it.sort_order } ?: listOf(
        Trend(0, "ترندهای اینستاگرام", "instagram", 1, "card",
            worlds.filter { it.is_instagram_trend }.map { it.id }),
        Trend(0, "ترندهای ایرانی", "iranian", 2, "round",
            worlds.filter { it.is_iranian_trend }.map { it.id }),
        Trend(0, "ترند ورزشی", "sport", 3, "round",
            worlds.filter { it.is_sport_trend }.map { it.id }),
        Trend(0, "ترند فصلی", "seasonal", 4, "round",
            worlds.filter { it.is_seasonal_trend }.map { it.id }),
    )
    // عضویت هر ترند: ترتیب دنیاها همان ترتیب worlds است (filter ترتیب
    // را حفظ می‌کند). ترند خالی: اینستاگرام → همه‌ی دنیاها؛ ایرانی →
    // تاریخی → featured؛ ورزشی/فصلی/سفارشی (کلید null) → پنهان.
    // اعضای ترند: دقیقاً به ترتیب world_ids خود ترند (نسخه‌ی ۱۰) —
    // قبلاً worlds.filter بود و ترتیب فهرست دنیاها را نگه می‌داشت،
    // برای همین مرتب‌سازی سروری در اپ دیده نمی‌شد.
    val worldsById = worlds.associateBy { it.id }
    fun trendMembers(t: Trend): List<World> {
        val ids = t.world_ids ?: emptyList()
        val members = ids.mapNotNull { worldsById[it] }
        if (members.isNotEmpty()) return members
        val key = (t.key ?: "").lowercase()
        return when {
            "instagram" in key -> worlds
            "iranian" in key -> worlds.filter { it.category_id == tarikhiId }
                .ifEmpty { worlds.filter { it.is_featured } }
            else -> emptyList()
        }
    }
    val renderedTrends = effectiveTrends.mapNotNull { t ->
        trendMembers(t).takeIf { it.isNotEmpty() }?.let { t to it }
    }
    val favWorlds = worlds.filter { it.id in favIds }
    // «تازه‌های هفته»: دنیاهای ۷ روز اخیر (جدیدترین اول)، حداکثر ۲۷ تا؛
    // اگر در این هفته دنیایی نیامده باشد، ۱۸ دنیای آخری که وارد شده‌اند.
    fun createdMillis(w: World): Long {
        return try {
            val s = (w.created_at ?: return 0L).replace("Z", "")
            java.time.LocalDateTime.parse(s).toInstant(java.time.ZoneOffset.UTC).toEpochMilli()
        } catch (_: Exception) {
            0L
        }
    }
    val weekAgo = System.currentTimeMillis() - 7L * 24 * 3600 * 1000
    // «تازه‌های هفته» با دخالت ادمین (نسخه‌ی ۱۰): سنجاق‌ها همیشه اول
    // (به ترتیب /worlds)، بعد خودکار ۷ روز اخیر، حداکثر ۲۷ تا؛ پنهان‌ها
    // هرگز نمی‌آیند. اگر هیچی نبود (نه سنجاق، نه تازه‌ی خودکار)،
    // ۱۸ دنیای آخر بدون پنهان‌ها. بدون دخالت ادمین، دقیقاً مثل قبل است.
    val freshPinned = worlds.filter { it.is_fresh_pinned }
    val freshAuto = worlds.filter {
        !it.is_fresh_pinned && !it.is_fresh_hidden && createdMillis(it) >= weekAgo
    }.sortedByDescending { createdMillis(it) }
    val fresh = (freshPinned + freshAuto).take(27)
    val freshFallback = worlds.filter {
        !it.is_fresh_hidden
    }.sortedByDescending { createdMillis(it) }.take(18)
    val shown = if (selected != null) {
        worlds.filter { it.category_id == selected }
    } else {
        fresh.ifEmpty { freshFallback }
    }
    // حالت کاروسل مال ردیف اول است، هر ترندی که باشد.
    val trendState = rememberLazyListState()
    val firstTrendSize = renderedTrends.firstOrNull()?.second?.size ?: 0
    val trendIndex by remember(trendState, firstTrendSize) {
        derivedStateOf {
            trendState.firstVisibleItemIndex.coerceIn(0, (firstTrendSize - 1).coerceAtLeast(0))
        }
    }

    // جای تبلیغ‌ها از تنظیم ادمین: زیر ترند چندم (هر ترندی که
    // آن‌جا باشد)؛ ترند کمتر از عدد یعنی زیر آخرین ترند رندرشده.
    val promoTrendIndex =
        minOf(promoAfterTrend, renderedTrends.size) - 1
    val adiveryTrendIndex =
        minOf(adiveryAfterTrend, renderedTrends.size) - 1
    val promoVisible = if (promoItemsFromServer) {
        promoItems.isNotEmpty()
    } else {
        slot1Ads.isNotEmpty()
    }

    PullRefreshLayout(onRefresh = { RefreshBus.refresh() }) {
    LazyColumn(
        modifier = Modifier.fillMaxSize().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        // بنر اعلان‌ها بالای همه‌ی محتوای خانه (بالای ترندها)؛
        // لیست خالی یعنی هیچ بنری و هیچ تغییری در چیدمان.
        items(announcements.filter { it.id !in dismissedAnnouncements }) { ann ->
            Card(
                shape = RoundedCornerShape(16.dp),
                colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
                elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(16.dp),
                    verticalAlignment = Alignment.Top,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(ann.title, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(ann.body, fontSize = 14.sp)
                    }
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        "✕",
                        fontSize = 16.sp,
                        color = themed(Color.Gray, Color(0xFFAAB4C4)),
                        modifier = Modifier.clickable {
                            dismissedAnnouncements = dismissedAnnouncements + ann.id
                        },
                    )
                }
            }
        }
        item {
            // v20: عنوان راست + آیکون جستجو چپ (در دایره‌ی سفید)؛
            // ضربه به آیکون مستقیم صفحه‌ی جستجو را باز می‌کند.
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    "چهره‌ساز",
                    fontWeight = FontWeight.Bold,
                    fontSize = 24.sp,
                    color = MaterialTheme.colorScheme.secondary,
                    modifier = Modifier.weight(1f),
                )
                // v24: پاکت کوچک کنار نشان سکه — وقتی مودال بدون ضربه
                // بسته شده (یا پاکت گرفته نشده) این‌جا می‌ماند، بدون
                // انقضا؛ ضربه رویش claim می‌کند.
                if (packetShowable && !showGift) {
                    WelcomePacketVisual(size = 38.dp, claiming = packetClaiming) {
                        claimPacket(fromModal = false)
                    }
                    Spacer(modifier = Modifier.width(8.dp))
                }
                // v24: نشان سکه بالای خانه سمت چپ — آیکون سکه +
                // موجودی (صفر با +)؛ ضربه صفحه‌ی خرید سکه را باز می‌کند.
                val coinBalance = BalanceStore.coins ?: 0
                Card(
                    shape = RoundedCornerShape(50),
                    colors = CardDefaults.cardColors(
                        containerColor = themed(Color.White, Color(0xFF1E293B)),
                    ),
                    elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
                    modifier = Modifier.clickable { showPacks = true },
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                    ) {
                        Icon(
                            Icons.Rounded.MonetizationOn,
                            contentDescription = "سکه",
                            tint = Color(0xFFE8B84B),
                            modifier = Modifier.size(22.dp),
                        )
                        Spacer(modifier = Modifier.width(4.dp))
                        Text(
                            if (coinBalance == 0) "0 +" else "$coinBalance",
                            fontWeight = FontWeight.Bold,
                            fontSize = 15.sp,
                        )
                    }
                }
                Spacer(modifier = Modifier.width(8.dp))
                Card(
                    shape = CircleShape,
                    colors = CardDefaults.cardColors(
                        containerColor = themed(Color.White, Color(0xFF1E293B)),
                    ),
                    elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
                ) {
                    IconButton(
                        onClick = onSearch,
                        modifier = Modifier.size(40.dp),
                    ) {
                        Icon(
                            Icons.Rounded.Search,
                            contentDescription = "جستجو",
                            tint = MaterialTheme.colorScheme.secondary,
                            modifier = Modifier.size(22.dp),
                        )
                    }
                }
            }
        }
        item {
            // v23: ردیف دایره‌ای دسته‌ها، یک ردیف بدون اسکرول —
            // «پیشنهادی» + ۵ دسته‌ی اصلی + «همه دسته‌ها» (۷ دایره)؛
            // اندازه‌ی دایره از عرض صفحه حساب می‌شود تا روی همه‌ی
            // گوشی‌ها جا شود. انتخاب همان selected قبلی است و
            // فیلتر/ترندها/تازه‌ها دقیقاً مثل قبل کار می‌کنند.
            // v24: پنج دسته‌ی وسط از ابتدای فهرست دسته‌های API
            // (مرتب‌شده‌ی سرور)؛ «پیشنهادی» اول و «همه دسته‌ها» آخر
            // ثابت‌اند.
            val mainCats = categories.take(5)
            BoxWithConstraints(modifier = Modifier.fillMaxWidth()) {
                val count = mainCats.size + 2
                val spacing = 8.dp
                val circle = ((maxWidth - spacing * (count - 1)) / count)
                    .coerceAtMost(64.dp)
                Row(
                    horizontalArrangement = Arrangement.spacedBy(spacing),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    CategoryCircle(
                        label = "پیشنهادی",
                        iconUrl = null,
                        icon = Icons.Rounded.AutoAwesome,
                        selected = selected == null,
                        circleSize = circle,
                        modifier = Modifier.weight(1f),
                    ) { selected = null }
                    mainCats.forEach { c ->
                        CategoryCircle(
                            label = c.name,
                            iconUrl = c.icon_url,
                            icon = categoryIcon(c),
                            selected = selected == c.id,
                            circleSize = circle,
                            modifier = Modifier.weight(1f),
                        ) { selected = c.id }
                    }
                    CategoryCircle(
                        label = "همه دسته‌ها",
                        iconUrl = null,
                        icon = Icons.Rounded.Apps,
                        selected = false,
                        circleSize = circle,
                        modifier = Modifier.weight(1f),
                    ) { showAllCategories = true }
                }
            }
        }
        // ترندها و تازه‌های هفته فقط در «پیشنهادی»؛ در دسته‌ها
        // فقط دنیاهای همان دسته نشان داده می‌شود.
        if (selected == null) {
        // ترندهای داینامیک به ترتیب sort_order؛ فقط در «پیشنهادی».
        // اسکرول کاروسل + نقطه‌ها فقط مال ردیف اول است (موقعیتی، نه
        // وابسته به کلید ترند)؛ بقیه ردیف‌های ساده‌اند. شکل آیتم از
        // display_type می‌آید: card → کارت مستطیلی، round → آواتار دایره‌ای.
        // علاقه‌مندی‌ها زیر اولین ترند رندرشده می‌آید و اگر هیچ ترندی
        // رندر نشود، بالای بخش‌هاست.
        if (renderedTrends.isEmpty() && promoVisible) {
            item {
                if (promoItemsFromServer) {
                    PromoItemsCarousel(
                        items = promoItems,
                        isMyket = StoreConfig.STORE_ID == "myket",
                    )
                } else {
                    Slot1Ads(ads = slot1Ads, isMyket = StoreConfig.STORE_ID == "myket")
                }
            }
        }
        if (renderedTrends.isEmpty() && slot2Visible) {
            item {
                AdiveryBannerSlot(slot2AppId, slot2PlacementId)
            }
        }
        if (renderedTrends.isEmpty() && favWorlds.isNotEmpty()) {
            item {
                Text("علاقه‌مندی‌ها", fontWeight = FontWeight.Bold, fontSize = 18.sp)
            }
            item {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    items(favWorlds) { w ->
                        WorldCard(w, { onWorld(w.id) }, Modifier.width(160.dp))
                    }
                }
            }
        }
        renderedTrends.forEachIndexed { index, (trend, members) ->
            item {
                Text(trend.name, fontWeight = FontWeight.Bold, fontSize = 18.sp)
            }
            item {
                if (trend.display_type == "round") {
                    // حلقه‌ی ترندهای دایره‌ای (نسخه‌ی ۱۰): گرادیان آبی
                    // تم (#1D6FE0→#0B3D91) به‌صورت قاب ۲ پیکسلی جدا، با ۴
                    // پیکسل فاصله از دایره؛ دایره‌ی بیرونی ۸۸، تصویر ۷۶.
                    // null یعنی پیش‌فرض روشن؛ خاموش = دایره‌ی ساده‌ی قبلی.
                    val ringOn = trend.show_ring != false
                    LazyRow(
                        state = if (index == 0) trendState else rememberLazyListState(),
                        horizontalArrangement = Arrangement.spacedBy(16.dp),
                    ) {
                        items(members) { w ->
                            Column(
                                horizontalAlignment = Alignment.CenterHorizontally,
                                modifier = Modifier.width(if (ringOn) 92.dp else 76.dp).clickable { onWorld(w.id) },
                            ) {
                                if (ringOn) {
                                    Box(
                                        modifier = Modifier.size(88.dp)
                                            .border(
                                                2.dp,
                                                Brush.linearGradient(
                                                    listOf(Color(0xFF1D6FE0), Color(0xFF0B3D91)),
                                                ),
                                                CircleShape,
                                            ),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        AsyncImage(
                                            model = w.sample_image_url,
                                            contentDescription = w.name,
                                            modifier = Modifier.size(76.dp).clip(CircleShape),
                                            contentScale = ContentScale.Crop,
                                        )
                                    }
                                } else {
                                    AsyncImage(
                                        model = w.sample_image_url,
                                        contentDescription = w.name,
                                        modifier = Modifier.size(72.dp).clip(CircleShape),
                                        contentScale = ContentScale.Crop,
                                    )
                                }
                                Spacer(modifier = Modifier.height(6.dp))
                                Text(
                                    w.name,
                                    fontSize = 12.sp,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    textAlign = TextAlign.Center,
                                )
                            }
                        }
                    }
                } else {
                    LazyRow(
                        state = if (index == 0) trendState else rememberLazyListState(),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        items(members) { w ->
                            WorldCard(w, { onWorld(w.id) }, Modifier.width(160.dp))
                        }
                    }
                }
            }
            if (index == 0) {
                item {
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Spacer(modifier = Modifier.weight(1f))
                        repeat(firstTrendSize) { i ->
                            Box(
                                modifier = Modifier
                                    .size(if (i == trendIndex) 8.dp else 6.dp)
                                    .background(
                                        if (i == trendIndex) MaterialTheme.colorScheme.primary
                                        else themed(Color.LightGray, Color(0xFF4A5568)),
                                        CircleShape,
                                    ),
                            )
                        }
                        Spacer(modifier = Modifier.weight(1f))
                    }
                }
                if (favWorlds.isNotEmpty()) {
                    item {
                        Text("علاقه‌مندی‌ها", fontWeight = FontWeight.Bold, fontSize = 18.sp)
                    }
                    item {
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(favWorlds) { w ->
                                WorldCard(w, { onWorld(w.id) }, Modifier.width(160.dp))
                            }
                        }
                    }
                }
            }
            // باکس/بنر یکپارچه زیر ترند انتخابی ادمین؛ promo_items
            // خالی یعنی رفتار قدیمی slot1 در همان جا. ادیوری زیر
            // ترند انتخابی خودش؛ هر دو یک جا باشند اول چرخه، بعد ادیوری.
            if (index == promoTrendIndex && promoVisible) {
                item {
                    if (promoItemsFromServer) {
                        PromoItemsCarousel(
                            items = promoItems,
                            isMyket = StoreConfig.STORE_ID == "myket",
                        )
                    } else {
                        Slot1Ads(ads = slot1Ads, isMyket = StoreConfig.STORE_ID == "myket")
                    }
                }
            }
            if (index == adiveryTrendIndex && slot2Visible) {
                item {
                    AdiveryBannerSlot(slot2AppId, slot2PlacementId)
                }
            }
        }
        item {
            Text("تازه‌های هفته", fontWeight = FontWeight.Bold, fontSize = 18.sp)
        }
        }
        if (shown.isEmpty()) {
            item {
                Text("دنیایی اینجا نیست؛ دسته‌ی دیگری را انتخاب کن.", color = themed(Color.Gray, Color(0xFFAAB4C4)))
            }
        } else {
            item {
                // ارتفاع شبکه از روی نسبت کارت حساب می‌شود تا اسکرول
                // تودرتو پیش نیاید (پیشنهادی ۳ ستون، دسته‌ها ۲ ستون).
                // در «پیشنهادی» (تازه‌ها) کارت‌ها یک‌پنجم کوتاه‌ترند.
                val cols = if (selected == null) 3 else 2
                val screenW = LocalConfiguration.current.screenWidthDp.dp
                val cardW = (screenW - 32.dp - 12.dp * (cols - 1)) / cols
                val cardH = cardW * 4 / 3 * if (selected == null) 0.8f else 1f
                val rows = (shown.size + cols - 1) / cols
                LazyVerticalGrid(
                    columns = GridCells.Fixed(cols),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    modifier = Modifier.height(
                        cardH * rows + 12.dp * (rows - 1).coerceAtLeast(0) + 8.dp
                    ),
                ) {
                    items(shown) { w ->
                        WorldCard(w, { onWorld(w.id) }, aspectRatio = if (selected == null) 0.9375f else 3f / 4f)
                    }
                }
            }
        }
    }
    }
    // v24: صفحه‌ی خرید سکه از نشان سکه‌ی خانه (همان PacksSheet).
    if (showPacks) {
        PacksSheet(
            onDismiss = { showPacks = false },
            onPurchased = { scope.launch { refreshMe() } },
            onError = { homeMessage = it },
            onLogin = {
                showPacks = false
                onLogin()
            },
            onGift = { homeMessage = "+$it سکه هدیه گرفتی" },
        )
    }
    // v24: پیام خانه (متن پاکت بعد از گرفتن از نشان کنار سکه، خطا،
    // هدیه‌ی خرید).
    homeMessage?.let { msg ->
        Dialog(onDismissRequest = { homeMessage = null }) {
            Card(
                shape = RoundedCornerShape(28.dp),
                colors = CardDefaults.cardColors(
                    containerColor = themed(Color.White, Color(0xFF1E293B)),
                ),
            ) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(24.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text(
                        msg,
                        fontWeight = FontWeight.Bold,
                        fontSize = 15.sp,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(16.dp))
                    Button(
                        onClick = { homeMessage = null },
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(50),
                    ) {
                        Text("باشه", fontWeight = FontWeight.Bold)
                    }
                }
            }
        }
    }
    // v23: «همه دسته‌ها» — شبکه‌ی تمام‌صفحه‌ی ۴ ستونه‌ی همه‌ی
    // دسته‌ها با آیکون و برچسب؛ ضربه به یک دسته همان انتخاب قبلی
    // (selected) را می‌گذارد و به خانه برمی‌گردد. دکمه/ژست برگشت
    // بدون هیچ تغییری به خانه برمی‌گردد.
    if (showAllCategories) {
        Dialog(
            onDismissRequest = { showAllCategories = false },
            properties = DialogProperties(usePlatformDefaultWidth = false),
        ) {
            Card(
                shape = RoundedCornerShape(0.dp),
                colors = CardDefaults.cardColors(
                    containerColor = themed(Color.White, Color(0xFF0F172A)),
                ),
                modifier = Modifier.fillMaxSize(),
            ) {
                Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        IconButton(onClick = { showAllCategories = false }) {
                            Icon(
                                Icons.AutoMirrored.Rounded.ArrowBack,
                                contentDescription = "برگشت",
                            )
                        }
                        Text(
                            "همه دسته‌ها",
                            fontWeight = FontWeight.Bold,
                            fontSize = 18.sp,
                        )
                    }
                    Spacer(modifier = Modifier.height(12.dp))
                    LazyVerticalGrid(
                        columns = GridCells.Fixed(4),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                        verticalArrangement = Arrangement.spacedBy(16.dp),
                        modifier = Modifier.fillMaxSize(),
                    ) {
                        item {
                            CategoryCircle(
                                label = "پیشنهادی",
                                iconUrl = null,
                                icon = Icons.Rounded.AutoAwesome,
                                selected = selected == null,
                                circleSize = 64.dp,
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                selected = null
                                showAllCategories = false
                            }
                        }
                        items(categories) { c ->
                            CategoryCircle(
                                label = c.name,
                                iconUrl = c.icon_url,
                                icon = categoryIcon(c),
                                selected = selected == c.id,
                                circleSize = 64.dp,
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                selected = c.id
                                showAllCategories = false
                            }
                        }
                    }
                }
            }
        }
    }
}

/** v23: آیکون داخلی هر دسته (وقتی ادمین icon_url نداده باشد) —
 *  نزدیک‌ترین آیکون متریال برای هر ۲۳ دسته؛ نام ناشناخته → Category. */
private fun categoryIcon(c: Category): ImageVector = when (c.name) {
    "ترند روز" -> Icons.Rounded.Whatshot
    "تولد" -> Icons.Rounded.Cake
    "فصلی" -> Icons.Rounded.Eco
    "انیمه" -> Icons.Rounded.Animation
    "گردشگری" -> Icons.Rounded.TravelExplore
    "مذهبی" -> Icons.Rounded.Mosque
    "مناسبت‌ها" -> Icons.Rounded.Celebration
    "ایرانی" -> Icons.Rounded.Flag
    "ورزشی" -> Icons.Rounded.SportsSoccer
    "سینمایی" -> Icons.Rounded.Movie
    "فانتزی" -> Icons.Rounded.Castle
    "تاریخی" -> Icons.Rounded.Museum
    "بازی" -> Icons.Rounded.SportsEsports
    "دخترانه" -> Icons.Rounded.Girl
    "کودک" -> Icons.Rounded.ChildCare
    "مشاغل" -> Icons.Rounded.Work
    "نوستالژی" -> Icons.Rounded.History
    "طبیعت" -> Icons.Rounded.Park
    "دهه ۸۰ میلادی" -> Icons.Rounded.Radio
    "انیمیشن" -> Icons.Rounded.MovieCreation
    "هنری" -> Icons.Rounded.Palette
    "کاربردی" -> Icons.Rounded.Handyman
    "آینده‌نگر" -> Icons.Rounded.RocketLaunch
    else -> when {
        "anime" in c.slug -> Icons.Rounded.Animation
        "sport" in c.slug -> Icons.Rounded.SportsSoccer
        "tarikhi" in c.slug || "history" in c.slug -> Icons.Rounded.Museum
        "game" in c.slug || "bazi" in c.slug -> Icons.Rounded.SportsEsports
        "movie" in c.slug || "cinema" in c.slug -> Icons.Rounded.Movie
        "nature" in c.slug || "tabiat" in c.slug -> Icons.Rounded.Park
        "travel" in c.slug || "gardeshgari" in c.slug -> Icons.Rounded.TravelExplore
        "birthday" in c.slug || "tavalod" in c.slug -> Icons.Rounded.Cake
        "kid" in c.slug || "koodak" in c.slug -> Icons.Rounded.ChildCare
        "job" in c.slug || "mashaghel" in c.slug -> Icons.Rounded.Work
        "art" in c.slug || "honari" in c.slug -> Icons.Rounded.Palette
        "future" in c.slug -> Icons.Rounded.RocketLaunch
        "trend" in c.slug -> Icons.Rounded.Whatshot
        else -> Icons.Rounded.Category
    }
}

/** v23: دایره‌ی یک دسته — آیکون ادمین (icon_url) اگر باشد، وگرنه
 *  آیکون داخلی؛ برچسب زیر دایره (حداکثر دو خط) و حلقه‌ی آبی برای
 *  دسته‌ی انتخاب‌شده. */
@Composable
private fun CategoryCircle(
    label: String,
    iconUrl: String?,
    icon: ImageVector,
    selected: Boolean,
    circleSize: Dp,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = modifier.clickable { onClick() },
    ) {
        Box(
            modifier = Modifier
                .size(circleSize)
                .clip(CircleShape)
                .background(
                    // پس‌زمینه روشن در هر دو تم تا خط‌های گرادیانی
                    // آیکون روی تم تاریک هم خوانا بمانند.
                    if (selected) Color(0xFFDCE7FF)
                    else themed(Color(0xFFF1F3F5), Color(0xFFE8EEF7)),
                ),
            contentAlignment = Alignment.Center,
        ) {
            if (!iconUrl.isNullOrBlank()) {
                AsyncImage(
                    model = iconUrl,
                    contentDescription = label,
                    // آیکون وسط دایره با حاشیه؛ بیرون نمی‌زند.
                    modifier = Modifier.size(circleSize * 0.62f),
                    contentScale = ContentScale.Fit,
                )
            } else {
                Icon(
                    icon,
                    contentDescription = label,
                    tint = if (selected) Color(0xFF2E5BFF) else Color(0xFF334155),
                    modifier = Modifier.size(circleSize * 0.5f),
                )
            }
            // حلقه‌ی انتخاب روی آیکون/عکس هم دیده شود.
            if (selected) {
                Box(
                    modifier = Modifier
                        .matchParentSize()
                        .border(2.5.dp, Color(0xFF2E5BFF), CircleShape),
                )
            }
        }
        Spacer(modifier = Modifier.height(4.dp))
        Text(
            label,
            fontSize = 11.sp,
            lineHeight = 13.sp,
            maxLines = 2,
            textAlign = TextAlign.Center,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
            color = if (selected) Color(0xFF2E5BFF)
            else themed(Color(0xFF334155), Color(0xFFD7DEE8)),
            modifier = Modifier.fillMaxWidth().height(26.dp),
        )
    }
}

/** v19 (6): اسلات ۱ — دو تبلیغ روشن → کاروسل سوایپی دستی (یک تبلیغ
 *  در هر صفحه، نقطه‌ها؛ بدون پخش خودکار — فقط سوایپِ خود کاربر)؛ یک
 *  تبلیغ → بنر ثابت؛ هیچ‌کدام → هیچ‌چیز. در فلِیور مایکت فقط دکمه‌ی
 *  «سایت» هست (بدون دکمه‌ی بازار). */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Slot1Ads(ads: List<Slot1Ad>, isMyket: Boolean) {
    if (ads.isEmpty()) return
    if (ads.size == 1) {
        Slot1AdBanner(ad = ads[0], isMyket = isMyket)
        return
    }
    val pagerState = rememberPagerState { ads.size }
    // v19: بدون پخش خودکار — فقط سوایپِ دستی کاربر (به دستور کاربر
    // ۲۰۲۶-۱۱-۲۹: پخش خودکار کلاً حذف شد، چون وسط سوایپ گیر می‌کرد).
    Column {
        HorizontalPager(
            state = pagerState,
            modifier = Modifier.fillMaxWidth(),
        ) { page ->
            Slot1AdBanner(ad = ads[page], isMyket = isMyket)
        }
        Spacer(modifier = Modifier.height(8.dp))
        Row(
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Spacer(modifier = Modifier.weight(1f))
            repeat(ads.size) { i ->
                Box(
                    modifier = Modifier
                        .size(if (i == pagerState.currentPage) 8.dp else 6.dp)
                        .background(
                            if (i == pagerState.currentPage) MaterialTheme.colorScheme.primary
                            else themed(Color.LightGray, Color(0xFF4A5568)),
                            CircleShape,
                        ),
                )
            }
            Spacer(modifier = Modifier.weight(1f))
        }
    }
}

@Composable
private fun Slot1AdBanner(ad: Slot1Ad, isMyket: Boolean) {
    val context = LocalContext.current
    fun openUrl(url: String) {
        if (url.isBlank()) return
        try {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (_: Exception) {
        }
    }
    Card(
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
        elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp)) {
            if (ad.imageUrl.isNotBlank()) {
                AsyncImage(
                    model = ad.imageUrl,
                    contentDescription = ad.title,
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                        .clickable { openUrl(ad.siteUrl) },
                    contentScale = ContentScale.FillWidth,
                )
                Spacer(modifier = Modifier.height(12.dp))
            }
            // v19 fix: آیکون کوچک کنار عنوان/متن — فقط وقتی آدرسش
            // پر است؛ خالی یعنی بدون آیکون، بدون جای خالی و بدون فاصله.
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.Top,
            ) {
                if (ad.iconUrl.isNotBlank()) {
                    AsyncImage(
                        model = ad.iconUrl,
                        contentDescription = null,
                        modifier = Modifier.size(44.dp).clip(RoundedCornerShape(12.dp)),
                        contentScale = ContentScale.Crop,
                    )
                    Spacer(modifier = Modifier.width(10.dp))
                }
                Column(modifier = Modifier.weight(1f)) {
                    if (ad.title.isNotBlank()) {
                        Text(ad.title, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        Spacer(modifier = Modifier.height(4.dp))
                    }
                    if (ad.body.isNotBlank()) {
                        Text(ad.body, fontSize = 14.sp)
                    }
                }
            }
            // v19 fix: هر دکمه فقط وقتی لینکش پر است؛ لینک خالی یعنی
            // آن دکمه اصلاً نیست. هر دو خالی باشند ردیف دکمه‌ها هم نیست.
            // «نصب» فقط در فلِیور بازار (در مایکت هیچ‌وقت نیست).
            val showInstall = !isMyket && ad.bazaarUrl.isNotBlank()
            val showSite = ad.siteUrl.isNotBlank()
            if (showInstall || showSite) {
                Spacer(modifier = Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (showInstall) {
                        Button(
                            onClick = { openUrl(ad.bazaarUrl) },
                        ) {
                            Text("نصب", fontWeight = FontWeight.Bold)
                        }
                    }
                    if (showSite) {
                        OutlinedButton(
                            onClick = { openUrl(ad.siteUrl) },
                        ) {
                            Text("سایت", fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }
    }
}

/** v19 (6): اسلات ۲ — بنر ادیوری 320×50 (BANNER). فقط در فلِیور بازار
 *  ساخته می‌شود؛ configure با APP_ID تنظیمات سرور، یک‌بار در هر پروسس. */
@Composable
private fun AdiveryBannerSlot(appId: String, placementId: String) {
    val context = LocalContext.current
    Box(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = Alignment.Center,
    ) {
        AndroidView(
            modifier = Modifier.width(320.dp).height(50.dp),
            factory = { ctx ->
                AdiveryInit.ensure(ctx, appId)
                AdiveryBannerAdView(ctx).apply {
                    setPlacementId(placementId)
                    setBannerSize(BannerSize.BANNER)
                    loadAd()
                }
            },
        )
    }
}


/** v24: متن پاکت بعد از گرفتن — متن تنظیمات با تعداد سکه؛ جای‌نگهدار
 *  {coins} اگر باشد پر می‌شود، متن خالی یعنی جمله‌ی پیش‌فرض و متن
 *  بدون عدد یعنی تعداد سکه به آن اضافه می‌شود. */
private fun formatPacketMessage(text: String?, coins: Int): String {
    val trimmed = text?.trim().orEmpty()
    if (trimmed.isEmpty()) return "پاکت هدیه‌ات باز شد؛ $coins سکه گرفتی!"
    var result = trimmed
    for (placeholder in listOf("{coins}", "{coin}", "{count}", "{سکه}", "%d")) {
        result = result.replace(placeholder, coins.toString())
    }
    val hasNumber = result.any { it.isDigit() || it in '۰'..'۹' }
    return if (hasNumber) result else "$result\n$coins سکه به موجودی‌ات اضافه شد"
}

/** v24: خود پاکت هدیه — پاکت قرمز با نشان طلایی؛ ضربه یعنی claim. */
@Composable
private fun WelcomePacketVisual(
    size: Dp,
    claiming: Boolean,
    onClick: () -> Unit,
) {
    Box(
        modifier = Modifier
            .size(size)
            .clip(RoundedCornerShape(size * 0.22f))
            .background(
                Brush.verticalGradient(
                    listOf(Color(0xFFE53935), Color(0xFFB71C1C)),
                ),
            )
            .border(1.5.dp, Color(0xFFE8B84B), RoundedCornerShape(size * 0.22f))
            .clickable(enabled = !claiming) { onClick() },
        contentAlignment = Alignment.Center,
    ) {
        Box(
            modifier = Modifier
                .size(size * 0.52f)
                .clip(CircleShape)
                .background(Color(0xFFE8B84B)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                Icons.Rounded.Redeem,
                contentDescription = "پاکت هدیه",
                tint = Color(0xFFB71C1C),
                modifier = Modifier.size(size * 0.34f),
            )
        }
    }
}

private fun openPromoUrl(context: Context, url: String?) {
    if (url.isNullOrBlank()) return
    try {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    } catch (_: Exception) {
    }
}

/** v24: چرخه‌ی یکپارچه‌ی باکس/بنر — چند آیتم یعنی کاروسل سوایپی
 *  دستی با نقطه‌ها (بدون پخش خودکار، مثل اسلات ۱ قدیمی)؛ یک آیتم
 *  یعنی کارت ثابت. آیتم‌ها از قبل مرتب و برای فروشگاه فعلی فعال‌اند. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun PromoItemsCarousel(items: List<PromoItem>, isMyket: Boolean) {
    if (items.isEmpty()) return
    if (items.size == 1) {
        PromoItemCard(item = items[0], isMyket = isMyket)
        return
    }
    val pagerState = rememberPagerState { items.size }
    Column {
        HorizontalPager(
            state = pagerState,
            modifier = Modifier.fillMaxWidth(),
        ) { page ->
            PromoItemCard(item = items[page], isMyket = isMyket)
        }
        Spacer(modifier = Modifier.height(8.dp))
        Row(
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Spacer(modifier = Modifier.weight(1f))
            repeat(items.size) { i ->
                Box(
                    modifier = Modifier
                        .size(if (i == pagerState.currentPage) 8.dp else 6.dp)
                        .background(
                            if (i == pagerState.currentPage) MaterialTheme.colorScheme.primary
                            else themed(Color.LightGray, Color(0xFF4A5568)),
                            CircleShape,
                        ),
                )
            }
            Spacer(modifier = Modifier.weight(1f))
        }
    }
}

@Composable
private fun PromoItemCard(item: PromoItem, isMyket: Boolean) {
    if (item.type.equals("banner", ignoreCase = true) &&
        !item.image_url.isNullOrBlank()
    ) {
        PromoBanner(item)
    } else {
        PromoBox(item, isMyket)
    }
}

/** v24: باکس پرومو — آیکون + عنوان + متن + دکمه‌ها: نصب (فقط بازار
 *  و bazaar_url پر)، سایت (site_url پر) و دکمه‌ی دلخواه (عنوان و
 *  لینک هر دو پر). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun PromoBox(item: PromoItem, isMyket: Boolean) {
    val context = LocalContext.current
    Card(
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
        elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.Top,
            ) {
                if (!item.icon_url.isNullOrBlank()) {
                    AsyncImage(
                        model = item.icon_url,
                        contentDescription = null,
                        modifier = Modifier.size(44.dp).clip(RoundedCornerShape(12.dp)),
                        contentScale = ContentScale.Crop,
                    )
                    Spacer(modifier = Modifier.width(10.dp))
                }
                Column(modifier = Modifier.weight(1f)) {
                    if (!item.title.isNullOrBlank()) {
                        Text(item.title, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        Spacer(modifier = Modifier.height(4.dp))
                    }
                    if (!item.body.isNullOrBlank()) {
                        Text(item.body, fontSize = 14.sp)
                    }
                }
            }
            val showInstall = !isMyket && !item.bazaar_url.isNullOrBlank()
            val showSite = !item.site_url.isNullOrBlank()
            val showCustom = !item.custom_button_title.isNullOrBlank() &&
                !item.custom_button_url.isNullOrBlank()
            if (showInstall || showSite || showCustom) {
                Spacer(modifier = Modifier.height(12.dp))
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (showInstall) {
                        Button(onClick = { openPromoUrl(context, item.bazaar_url) }) {
                            Text("نصب", fontWeight = FontWeight.Bold)
                        }
                    }
                    if (showSite) {
                        OutlinedButton(onClick = { openPromoUrl(context, item.site_url) }) {
                            Text("سایت", fontWeight = FontWeight.Bold)
                        }
                    }
                    if (showCustom) {
                        OutlinedButton(
                            onClick = { openPromoUrl(context, item.custom_button_url) },
                        ) {
                            Text(item.custom_button_title!!, fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }
    }
}

/** v24: بنر پرومو — عکس کامل قابل کلیک به link_url؛ دکمه فقط وقتی
 *  button_title پر است. */
@Composable
private fun PromoBanner(item: PromoItem) {
    val context = LocalContext.current
    Card(
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = themed(Color.White, Color(0xFF1E293B))),
        elevation = CardDefaults.cardElevation(defaultElevation = 4.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            AsyncImage(
                model = item.image_url,
                contentDescription = item.title,
                modifier = Modifier.fillMaxWidth()
                    .clickable { openPromoUrl(context, item.link_url) },
                contentScale = ContentScale.FillWidth,
            )
            if (!item.button_title.isNullOrBlank()) {
                Button(
                    onClick = { openPromoUrl(context, item.link_url) },
                    modifier = Modifier.align(Alignment.BottomStart).padding(12.dp),
                ) {
                    Text(item.button_title, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}
