package ir.inourai.newapp.ui.screens
import ir.inourai.newapp.ui.theme.themed

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.farsitel.bazaar.BazaarClientProxy
import com.farsitel.bazaar.core.BazaarSignIn
import com.farsitel.bazaar.core.model.BazaarSignInOptions
import com.farsitel.bazaar.core.model.SignInOption
import ir.inourai.newapp.billing.StoreConfig
import ir.inourai.newapp.data.Api
import ir.inourai.newapp.data.BazaarLoginRequest
import ir.inourai.newapp.data.OtpRequest
import ir.inourai.newapp.data.OtpVerify
import ir.inourai.newapp.data.Session
import java.io.IOException
import kotlinx.coroutines.launch
import retrofit2.HttpException

/** ورود با موبایل — با همان متن‌های شیت اپ مرجع: «شماره موبایلت را وارد
 *  کن؛ با اولین ورود ۱ تصویر هدیه می‌گیری»، «کد ۶ رقمی»، «کد تأیید
 *  ارسال شد.»، «تأیید و ورود». */
@Composable
fun LoginScreen(onDone: () -> Unit) {
    val context = LocalContext.current
    // v13: Bazaar login اول است؛ OTP فقط وقتی نشان داده می‌شود که
    // کاربر «ورود با موبایل» را بزند یا ورود با بازار ناموفق باشد.
    // v19 (0): فلِیور مایکت پیش‌فرض با OTP شروع می‌کند (ورود با بازار
    // آنجا پیش‌فرض خاموش است)؛ اگر تنظیم سرور آن را روشن کند، به
    // صفحه‌ی اول (بازار) برمی‌گردد.
    var showOtp by remember { mutableStateOf(StoreConfig.STORE_ID == "myket") }
    var mobile by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var sent by remember { mutableStateOf(false) }
    // خطا در اسنک‌بار پایین صفحه نشان داده می‌شود (متن کوتاه فارسی،
    // هرگز متن خام)؛ seq کاری می‌کند که دو خطای یکسان پشت سر هم هم
    // هر دو نمایش داده شوند.
    var error by remember { mutableStateOf<String?>(null) }
    // v16: خطای ارسال کد (۵۰۲/۵۰۳) هم‌زمان با اسنک‌بار، به‌صورت
    // متنی ثابت زیر دکمه‌ی ارسال هم نشان داده می‌شود تا دکمه‌ی
    // «ورود با بازار» زیر همان خطا بماند و با محوشدن اسنک‌بار گم نشود.
    var otpInlineError by remember { mutableStateOf<String?>(null) }
    var showBazaarFallback by remember { mutableStateOf(false) }
    var snackSeq by remember { mutableStateOf(0) }
    val snackbarHostState = remember { SnackbarHostState() }
    fun showError(msg: String) {
        error = msg
        snackSeq++
    }
    LaunchedEffect(snackSeq) {
        val msg = error ?: return@LaunchedEffect
        snackbarHostState.showSnackbar(msg, duration = SnackbarDuration.Long)
        error = null
    }
    val scope = rememberCoroutineScope()
    // v13: ورود با بازار (native in-app flow) — accountId تنها چیزی
    // است که بازار برمی‌گرداند؛ با همان به سرور لاگین می‌کنیم. هر
    // شکستی (بازار نصب نیست، کاربر رد کرد، شبکه) بی‌صدا به OTP می‌رود.
    val bazaarLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        val account = try {
            result.data?.let { BazaarSignIn.getSignedInAccountFromIntent(it) }
        } catch (_: Exception) {
            null
        }
        if (account == null) {
            showOtp = true
            return@rememberLauncherForActivityResult
        }
        scope.launch {
            try {
                val res = Api.service.bazaarLogin(
                    BazaarLoginRequest(account.accountId, store = StoreConfig.STORE_ID),
                )
                Session.token = res.token
                // v24: توکن تازه‌سازی + وضعیت پاکت/هدیه برای مودال خانه.
                Session.refreshToken = res.refresh_token
                Session.justRegistered = res.is_new == true
                Session.loginWelcomePacket = res.welcome_packet
                Session.loginEntryGiftEnabled = res.entry_gift_enabled
                onDone()
            } catch (_: Exception) {
                showOtp = true
            }
        }
    }
    fun startBazaarSignIn() {
        try {
            if (!BazaarClientProxy.isBazaarInstalledOnDevice(context)) {
                showOtp = true
                return
            }
            val client = BazaarSignIn.getClient(
                context,
                BazaarSignInOptions.Builder(SignInOption.DEFAULT_SIGN_IN).build(),
            )
            bazaarLauncher.launch(client.getSignInIntent())
        } catch (_: Exception) {
            showOtp = true
        }
    }
    // وعده‌ی هدیه فقط وقتی تنظیم روشن است؛ خطا در خواندن یعنی متن فعلی می‌ماند.
    var giftOn by remember { mutableStateOf(true) }
    // v19 (0): ورود با بازار در فلِیور مایکت — پیش‌فرض خاموش است
    // (کلید myket_bazaar_login_disabled: «1» یا نبودن یعنی خاموش؛ فقط
    // «0» یعنی روشن). در فلِیور بازار همیشه روشن است و دست نمی‌خورد.
    var bazaarLoginAllowed by remember { mutableStateOf(StoreConfig.STORE_ID != "myket") }
    LaunchedEffect(Unit) {
        try {
            val settings = Api.service.publicSettings()
            val v = settings.entry_gift_enabled
            giftOn = v != "0" && !v.equals("false", ignoreCase = true)
            if (StoreConfig.STORE_ID == "myket") {
                bazaarLoginAllowed = settings.myket_bazaar_login_disabled == "0"
                // اگر سرور ورود با بازار را در مایکت روشن کرده باشد،
                // صفحه‌ی اول (بازار) نشان داده می‌شود.
                if (bazaarLoginAllowed) showOtp = false
            }
        } catch (_: Exception) { }
    }

    Box(modifier = Modifier.fillMaxSize()) {
    if (!showOtp && bazaarLoginAllowed) {
        // v13: انتخاب روش ورود — دکمه‌ی بازار بزرگ و سبز و اول،
        // «ورود با موبایل» کوچک و ساده زیر آن.
        Column(
            modifier = Modifier.fillMaxSize().padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("ورود", fontWeight = FontWeight.Bold, fontSize = 20.sp)
            Text(
                "با حساب کافه‌بازارت وارد شو؛ سریع و امن.",
                color = themed(Color.Gray, Color(0xFFAAB4C4)),
                fontSize = 14.sp,
            )
            Spacer(modifier = Modifier.height(4.dp))
            // v14: متن دکمه‌ی بازار — هدیه‌ی ورودی + «یک لمس، بدون پیامک».
            // هدیه دست نخورده است؛ فقط جمله‌ی روی دکمه عوض شده.
            Button(
                onClick = { startBazaarSignIn() },
                modifier = Modifier.fillMaxWidth().height(64.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = Color(0xFF0EA960),
                    contentColor = Color.White,
                ),
                shape = RoundedCornerShape(16.dp),
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("با بازار وارد شو، ۱ عکس رایگان اضافه بگیر", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                    Text("یک لمس، بدون پیامک", fontSize = 12.sp, color = Color.White.copy(alpha = 0.85f))
                }
            }
            TextButton(
                onClick = { showOtp = true },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("ورود با موبایل", fontSize = 14.sp)
            }
        }
    } else {
    Column(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("ورود با موبایل", fontWeight = FontWeight.Bold, fontSize = 20.sp)
        Text(
            if (giftOn) "شماره موبایلت را وارد کن؛ با اولین ورود ۱ تصویر هدیه می‌گیری."
            else "شماره موبایلت را وارد کن.",
            color = themed(Color.Gray, Color(0xFFAAB4C4)),
            fontSize = 14.sp,
        )
        Spacer(modifier = Modifier.height(4.dp))
        OutlinedTextField(
            value = mobile,
            onValueChange = { mobile = it },
            label = { Text("شماره موبایل") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            shape = RoundedCornerShape(16.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedContainerColor = themed(Color.White, Color(0xFF1E293B)),
                unfocusedContainerColor = themed(Color.White, Color(0xFF1E293B)),
                focusedBorderColor = Color(0xFF1D6FE0),
                unfocusedBorderColor = themed(Color(0xFFD4DCE8), Color(0xFF3A465C)),
            ),
        )
        if (!sent) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Button(
                    onClick = {
                        scope.launch {
                            try {
                                val resp = Api.service.otpRequest(OtpRequest(mobile, store = StoreConfig.STORE_ID))
                                if (resp.isSuccessful) {
                                    otpInlineError = null
                                    showBazaarFallback = false
                                    sent = true
                                } else when (resp.code()) {
                                    // v16: ورود با پیامک از ادمین خاموش است؛
                                    // کاربر به ورود با بازار هدایت می‌شود.
                                    503 -> {
                                        // v19 (0): در مایکت ورود با بازار
                                        // پیش‌فرض خاموش است، پس ارجاع به
                                        // آن داده نمی‌شود.
                                        otpInlineError = if (StoreConfig.STORE_ID == "myket" && !bazaarLoginAllowed) {
                                            "ورود با پیامک غیرفعال است"
                                        } else {
                                            "ورود با پیامک غیرفعال است؛ لطفاً از ورود با بازار استفاده کنید"
                                        }
                                        showBazaarFallback = true
                                        showError(otpInlineError!!)
                                    }
                                    // v16: ارسال پیامک ناموفق بود؛ راه
                                    // جایگزین (ورود با بازار) گفته می‌شود.
                                    502 -> {
                                        otpInlineError = "ارسال کد ناموفق بود؛ می‌توانید با بازار هم وارد شوید"
                                        showBazaarFallback = true
                                        showError(otpInlineError!!)
                                    }
                                    429 -> showError("تعداد درخواست زیاد است؛ کمی بعد دوباره تلاش کن")
                                    400 -> showError("شماره موبایل معتبر نیست")
                                    else -> showError("ارسال کد ناموفق بود")
                                }
                            } catch (e: Exception) {
                                showError(
                                    if (e is IOException) "مشکل شبکه؛ دوباره تلاش کن"
                                    else "ارسال کد ناموفق بود"
                                )
                            }
                        }
                    },
                    modifier = Modifier.weight(1f),
                ) {
                    Text("ارسال کد")
                }
            }
            // v16: وقتی ارسال کد ناموفق است (۵۰۲/۵۰۳)، خطا به‌صورت
            // ثابت همین‌جا می‌ماند و دکمه‌ی «ورود با بازار» زیر آن،
            // همان جریان ورود با بازار را باز می‌کند.
            otpInlineError?.let {
                Text(it, color = themed(Color(0xFFB00020), Color(0xFFFF8A80)), fontSize = 14.sp)
            }
            // v19 (0): دکمه‌ی «ورود با بازار» فقط وقتی ورود با بازار در
            // همین فلِیور مجاز است (در مایکتِ پیش‌فرض هرگز نمی‌آید).
            if (showBazaarFallback && bazaarLoginAllowed) {
                Button(
                    onClick = { startBazaarSignIn() },
                    modifier = Modifier.fillMaxWidth().height(56.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = Color(0xFF0EA960),
                        contentColor = Color.White,
                    ),
                    shape = RoundedCornerShape(16.dp),
                ) {
                    Text("ورود با بازار", fontWeight = FontWeight.Bold, fontSize = 15.sp)
                }
            }
        } else {
            OutlinedTextField(
                value = code,
                onValueChange = { code = it },
                label = { Text("کد ۶ رقمی") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedContainerColor = themed(Color.White, Color(0xFF1E293B)),
                    unfocusedContainerColor = themed(Color.White, Color(0xFF1E293B)),
                    focusedBorderColor = Color(0xFF1D6FE0),
                    unfocusedBorderColor = themed(Color(0xFFD4DCE8), Color(0xFF3A465C)),
                ),
            )
            Text("کد ۶ رقمی پیامک‌شده را وارد کن.", color = themed(Color.Gray, Color(0xFFAAB4C4)), fontSize = 13.sp)
            Text(
                "کد تأیید ارسال شد.",
                color = themed(Color(0xFF1B7A3D), Color(0xFF6FCE8F)),
                fontSize = 13.sp,
                modifier = Modifier.align(Alignment.Start),
            )
            Button(
                onClick = {
                    scope.launch {
                        try {
                            val res = Api.service.otpVerify(
                                OtpVerify(mobile, code, store = StoreConfig.STORE_ID),
                            )
                            Session.token = res.token
                            // v24: توکن تازه‌سازی + وضعیت پاکت/هدیه برای مودال خانه.
                            Session.refreshToken = res.refresh_token
                            Session.justRegistered = res.is_new == true
                            Session.loginWelcomePacket = res.welcome_packet
                            Session.loginEntryGiftEnabled = res.entry_gift_enabled
                            onDone()
                        } catch (e: Exception) {
                            // سرور برای «کد نیست»، «تلاش‌ها تمام شده»،
                            // «منقضی» و «اشتباه» همه ۴۰۱ می‌دهد؛ پس
                            // پیام، هر دو حالت محتمل را پوشش می‌دهد.
                            showError(
                                when {
                                    e is HttpException && e.code() == 429 ->
                                        "تعداد درخواست زیاد است؛ کمی بعد دوباره تلاش کن"
                                    e is HttpException && e.code() == 401 ->
                                        "کد اشتباه است یا منقضی شده است"
                                    e is IOException ->
                                        "مشکل شبکه؛ دوباره تلاش کن"
                                    else -> "کد اشتباه است"
                                }
                            )
                        }
                    }
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("تأیید و ورود")
            }
        }
    }
    }
    SnackbarHost(
        hostState = snackbarHostState,
        modifier = Modifier.align(Alignment.BottomCenter).padding(16.dp),
    )
    }
}
