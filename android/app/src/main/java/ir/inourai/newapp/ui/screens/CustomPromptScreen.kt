package ir.inourai.newapp.ui.screens

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.CameraAlt
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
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
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import coil.compose.AsyncImage
import ir.inourai.newapp.data.Api
import ir.inourai.newapp.data.Balance
import ir.inourai.newapp.data.BalanceStore
import ir.inourai.newapp.data.CustomGenerationRequest
import ir.inourai.newapp.data.CustomPromptSuggestRequest
import ir.inourai.newapp.data.GenerationTracker
import ir.inourai.newapp.data.PromptSuggestion
import ir.inourai.newapp.data.Session
import ir.inourai.newapp.data.UserError
import ir.inourai.newapp.data.friendlyGenerationError
import ir.inourai.newapp.data.networkError
import ir.inourai.newapp.data.userError
import ir.inourai.newapp.service.GenerationPollService
import ir.inourai.newapp.ui.theme.themed
import java.io.File
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

/** سقف طول پرامپت (کاراکتر) — مثل سرور؛ سرور هم همین سقف را اعمال می‌کند. */
private const val CUSTOM_PROMPT_MAX_CHARS = 500

/** v25: حداکثر عکس ورودی در «عکس سفارشی» و دنیاها. */
private const val CUSTOM_MAX_INPUT_PHOTOS = 4

/** قیمت بخش سفارشی (سکه) — آینه‌ی کلید سرور custom_prompt_coins
 *  (پیش‌فرض ۱۰)؛ سرور موقع رزرو مرجع نهایی است (۴۰۲ اگر کم باشد). */
private const val CUSTOM_PROMPT_COINS = 10

/** بخش سفارشی فقط با سکه است — هیچ قرص «هدیه» اینجا نیست. */

/** سلفی انتخاب‌شده را به فایل واقعی در کش تبدیل می‌کند تا آپلود شود
 *  (مثل CreateScreens). */
private fun uriToFile(context: Context, uri: Uri): File {
    val out = File(context.cacheDir, "selfie_${System.nanoTime()}.jpg")
    context.contentResolver.openInputStream(uri)?.use { input ->
        out.outputStream().use { output -> input.copyTo(output) }
    }
    return out
}

/** عدد را با ارقام فارسی برمی‌گرداند (مثل CreateScreens). */
private fun toPersianDigits(n: Int): String {
    val fa = "۰۱۲۳۴۵۶۷۸۹"
    return n.toString().map { c -> if (c in '0'..'9') fa[c - '0'] else c }.joinToString("")
}

/** متن خطای سرور از بدنه‌ی JSON ‏{"error": "..."}؛ null یعنی بدنه خوانا نیست. */
private fun serverErrorMessage(e: HttpException): String? {
    return try {
        val body = e.response()?.errorBody()?.string() ?: return null
        JSONObject(body).optString("error").takeIf { it.isNotBlank() }
    } catch (_: Exception) {
        null
    }
}

/** قاب نقطه‌چین (مثل موکاپ باکس انتخاب عکس). */
private fun Modifier.dashedBorder(color: Color): Modifier = drawBehind {
    val strokeWidth = 1.5.dp.toPx()
    val dash = 8.dp.toPx()
    val gap = 6.dp.toPx()
    drawRoundRect(
        color = color,
        topLeft = Offset(strokeWidth / 2, strokeWidth / 2),
        size = Size(size.width - strokeWidth, size.height - strokeWidth),
        cornerRadius = CornerRadius(16.dp.toPx()),
        style = Stroke(
            width = strokeWidth,
            pathEffect = PathEffect.dashPathEffect(floatArrayOf(dash, gap), 0f),
        ),
    )
}

/** صفحه‌ی «عکس سفارشی» (نسخه‌ی ۲۰، بازار): پرامپت کاربر + عکس
 *  اختیاری → ساخت با مدل پولی؛ نتیجه مثل دنیاها به «تصاویر من» می‌رود.
 *  هیچ قید ثابتی به پرامپت اضافه نمی‌شود — همان‌طور که نوشته شده می‌رود. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CustomPromptScreen(
    onLogin: () -> Unit,
    onDone: (Long) -> Unit,
) {
    val context = LocalContext.current
    var prompt by remember { mutableStateOf("") }
    var inlineError by remember { mutableStateOf<String?>(null) }
    // v25: تا ۴ عکس ورودی (دنیاها هم همین سقف را دارند).
    var picked by remember { mutableStateOf<List<Uri>>(emptyList()) }
    // v25: تنظیم ادمین چندعکسی عکس سفارشی؛ خاموش یعنی فقط یک عکس.
    // پیش‌فرض فعال است و با تنظیمات عمومی تازه می‌شود.
    var multiPhotoEnabled by remember { mutableStateOf(true) }
    val maxPhotos = if (multiPhotoEnabled) CUSTOM_MAX_INPUT_PHOTOS else 1
    var cameraUri by remember { mutableStateOf<Uri?>(null) }
    var history by remember { mutableStateOf<List<String>>(emptyList()) }
    var balance by remember { mutableStateOf<Balance?>(null) }
    // v21 (1): قیمت زنده‌ی بخش از سرور (app-config)؛ پیش‌فرض همان ۱۰ ثابت
    // قدیمی است تا اگر خواندنش شکست خورد، نمایش و بررسی سکه عوض نشود.
    var promptCoins by remember { mutableStateOf(CUSTOM_PROMPT_COINS) }
    // v23: «بهبود پرامپت» — دکمه فقط وقتی تنظیم سرور روشن باشد
    // (custom_prompt_improve_enabled == "1") دیده می‌شود؛ خاموش یا
    // خوانده‌نشده یعنی اصلاً دکمه‌ای نیست. پیشنهادها هرگز خودکار
    // جای پرامپت کاربر نمی‌نشینند؛ انتخاب با خود اوست.
    var improveEnabled by remember { mutableStateOf(false) }
    var improving by remember { mutableStateOf(false) }
    var suggestions by remember { mutableStateOf<List<PromptSuggestion>?>(null) }
    var selectedSuggestion by remember { mutableStateOf(0) }
    var jobId by remember { mutableStateOf<Long?>(null) }
    var building by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf<String?>(null) }
    // کانال خطا: اسنک‌بار پایین صفحه، مثل صفحه‌ی ساخت دنیا؛ متن خام
    // exception هرگز اینجا نمی‌آید.
    val snackbarHostState = remember { SnackbarHostState() }
    var snack by remember { mutableStateOf<UserError?>(null) }
    var snackRetry by remember { mutableStateOf<(() -> Unit)?>(null) }
    var snackSeq by remember { mutableStateOf(0) }
    fun showSnack(ue: UserError, retry: (() -> Unit)? = null) {
        snack = ue
        snackRetry = retry
        snackSeq++
    }
    LaunchedEffect(snackSeq) {
        val ue = snack ?: return@LaunchedEffect
        val result = snackbarHostState.showSnackbar(
            message = ue.message,
            actionLabel = if (ue.retryable) "تلاش دوباره" else null,
            duration = SnackbarDuration.Long,
        )
        if (result == SnackbarResult.ActionPerformed) snackRetry?.invoke()
        snack = null
        snackRetry = null
    }
    var showPicker by remember { mutableStateOf(false) }
    var showPacks by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    // v25: انتخاب چندتایی از گالری؛ سقف ۴ عکس همین‌جا اعمال می‌شود
    // (اگر بیشتر انتخاب شود، فقط تا سقف برداشته و به کاربر گفته می‌شود).
    val galleryLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.GetMultipleContents(),
    ) { uris ->
        if (uris.isNotEmpty()) {
            val room = maxPhotos - picked.size
            val fresh = uris.filter { it !in picked }
            picked = (picked + fresh).take(maxPhotos)
            if (fresh.size > room) {
                notice = "حداکثر ۴ عکس می‌تونی انتخاب کنی؛ اضافه‌ها برداشته نشد"
            } else {
                notice = null
            }
        }
        showPicker = false
    }
    val singleGalleryLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.GetContent(),
    ) { uri ->
        if (uri != null) {
            picked = listOf(uri)
            notice = null
        }
        showPicker = false
    }
    val cameraLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.TakePicture(),
    ) { ok ->
        if (ok) {
            cameraUri?.let { uri ->
                if (multiPhotoEnabled) {
                    if (picked.size < maxPhotos && uri !in picked) {
                        picked = picked + uri
                    }
                } else {
                    picked = listOf(uri)
                }
            }
        }
        showPicker = false
    }
    val cameraPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) {
            val dir = File(context.cacheDir, "camera").apply { mkdirs() }
            val file = File(dir, "camera_${System.currentTimeMillis()}.jpg")
            val uri = FileProvider.getUriForFile(
                context, "${context.packageName}.fileprovider", file
            )
            cameraUri = uri
            cameraLauncher.launch(uri)
        } else {
            notice = "برای دوربین اجازه لازم است"
            showPicker = false
        }
    }
    // اجازه‌ی نوتیفیکیشن (اندروید ۱۳+)؛ اگر ندهد هم ساخت درون‌اپ کار می‌کند.
    val notificationPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { }

    fun refreshBalance() {
        scope.launch {
            try {
                val fresh = Api.service.balance()
                balance = fresh
                // v21 (4): خواندنِ موفق در حالتِ مشترک هم ثبت می‌شود.
                BalanceStore.updateCoins(fresh.coins)
            } catch (_: Exception) {
                balance = null
            }
        }
    }

    // v21 (1): قیمت بخش از app-config خوانده می‌شود؛ شکست یعنی همان
    // پیش‌فرض ۱۰ — نمایش و بررسی «سکه کافی» با عدد روز سرور است.
    fun refreshPrice() {
        scope.launch {
            promptCoins = try {
                Api.service.appConfig().custom_prompt_coins
                    .takeIf { it > 0 } ?: CUSTOM_PROMPT_COINS
            } catch (_: Exception) {
                CUSTOM_PROMPT_COINS
            }
        }
    }

    // v23: روشن/خاموش بودن «بهبود پرامپت» از تنظیمات عمومی؛ خطا در
    // خواندن یعنی دکمه نشان داده نمی‌شود (fail-closed برای این دکمه).
    fun refreshImproveEnabled() {
        scope.launch {
            try {
                val settings = Api.service.publicSettings()
                improveEnabled = settings.custom_prompt_improve_enabled == "1"
                multiPhotoEnabled = settings.custom_multi_photo_enabled != "0"
                if (!multiPhotoEnabled) picked = picked.take(1)
            } catch (_: Exception) {
                improveEnabled = false
            }
        }
    }

    // v23: دو پیشنهاد بهتر برای پرامپت فعلی؛ رایگان است و پرامپت
    // کاربر تا وقتی خودش روی یک کارت نزند عوض نمی‌شود. خطا یعنی
    // پیام ملایم و پرامپت دست‌نخورده.
    fun improvePrompt() {
        if (improving) return
        val text = prompt.trim()
        if (text.isEmpty()) {
            inlineError = "اول پرامپت رو بنویس."
            return
        }
        improving = true
        suggestions = null
        scope.launch {
            try {
                val resp = Api.service.suggestCustomPrompt(
                    CustomPromptSuggestRequest(prompt = text)
                )
                val list = resp.suggestions.filter { it.en.isNotBlank() }.take(2)
                if (list.isEmpty()) {
                    showSnack(UserError("پیشنهادی نیومد؛ با همون پرامپت خودت ادامه بده", false))
                } else {
                    selectedSuggestion = 0
                    suggestions = list
                }
            } catch (_: Exception) {
                showSnack(UserError("بهبود پرامپت نشد؛ دوباره تلاش کن", false))
            } finally {
                improving = false
            }
        }
    }

    LaunchedEffect(Unit) {
        refreshImproveEnabled()
        if (Session.token != null) {
            refreshBalance()
            refreshPrice()
            try {
                history = Api.service.myCustomPrompts()
            } catch (_: Exception) {
            }
        }
    }

    // موجودی در هر بار بازگشت به صفحه تازه شود تا بررسی «سکه کافی»
    // با عدد روز باشد.
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        val observer = androidx.lifecycle.LifecycleEventObserver { _, event ->
            if (event == androidx.lifecycle.Lifecycle.Event.ON_RESUME && Session.token != null) {
                refreshBalance()
                refreshPrice()
                refreshImproveEnabled()
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    // نظرسنجی وضعیت job تا آماده‌شدن (مثل صفحه‌ی ساخت دنیا).
    LaunchedEffect(jobId) {
        val id = jobId ?: return@LaunchedEffect
        var failures = 0
        var pollErrorShown = false
        while (true) {
            delay(3000)
            try {
                val st = Api.service.generation(id)
                failures = 0
                if (st.status == "done") {
                    GenerationPollService.stop(context)
                    val doneId = id
                    jobId = null
                    onDone(doneId)
                    break
                }
                if (st.status == "failed") {
                    GenerationPollService.stop(context)
                    showSnack(UserError(friendlyGenerationError(st.error), false))
                    jobId = null
                    break
                }
            } catch (_: Exception) {
                failures++
                if (failures >= 3 && !pollErrorShown) {
                    pollErrorShown = true
                    showSnack(networkError())
                }
            }
        }
    }

    val isWorking = jobId != null
    // سکه‌ی ناکافی: لاگین‌کرده و سکه‌اش از قیمت بخش کمتر است — قبل از
    // تلاش ساخت نشان داده می‌شود (هدیه اینجا مصرف نمی‌شود).
    val insufficient = Session.token != null && balance != null &&
        (BalanceStore.coins ?: balance?.coins ?: 0) < promptCoins

    // ساخت تصویر: پرامپت خالی/بلند اول سمت کاربر چک می‌شود؛ کلمه‌ی
    // ممنوعه (۴۲۲) سمت سرور است و متن دقیق خودش نشان داده می‌شود.
    // با عکس → آپلود + input_url؛ بدون عکس → تولید متنی.
    fun startBuild() {
        if (building) return
        if (Session.token == null) {
            onLogin()
            return
        }
        val text = prompt.trim()
        if (text.isEmpty()) {
            inlineError = "اول پرامپت رو بنویس."
            return
        }
        if (text.length > CUSTOM_PROMPT_MAX_CHARS) {
            inlineError = "پرامپتت طولانیه؛ کوتاه‌ترش کن."
            return
        }
        inlineError = null
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(
                context, Manifest.permission.POST_NOTIFICATIONS
            ) != PackageManager.PERMISSION_GRANTED
        ) {
            notificationPermissionLauncher.launch(
                Manifest.permission.POST_NOTIFICATIONS
            )
        }
        building = true
        scope.launch {
            try {
                // v25: هر عکس جدا آپلود می‌شود؛ input_urls همه و
                // input_url اولی (سازگاری). بدون عکس هر دو null.
                val inputUrls = picked.map { Api.uploadFile(uriToFile(context, it)) }
                val created = Api.service.createCustomGeneration(
                    CustomGenerationRequest(
                        prompt = text,
                        input_url = inputUrls.firstOrNull(),
                        input_urls = inputUrls.ifEmpty { null },
                    )
                )
                jobId = created.id
                // v23: دکمه‌ی شناور «در حال ساخت عکس...» روی همه‌ی صفحه‌ها.
                GenerationTracker.start(created.id)
                GenerationPollService.start(context, created.id)
            } catch (e: Exception) {
                if (e is HttpException && e.code() == 402) {
                    // سکه ناکافی: موجودی تازه می‌شود تا حالت
                    // «سکه کافی نداری» بیاید.
                    refreshBalance()
                } else if (e is HttpException && e.code() == 401) {
                    onLogin()
                } else if (e is HttpException && e.code() == 422) {
                    // کلمه‌ی ممنوعه: متن دقیق سرور؛ هیچ سکه‌ای کم نشده است.
                    val msg = serverErrorMessage(e)
                        ?: "پرامپتت یه کلمه غیرمجاز داره؛ عوضش کن و دوباره بزن."
                    showSnack(UserError(msg, false))
                } else {
                    val ue = userError(e)
                    showSnack(ue, if (ue.retryable) { { startBuild() } } else null)
                }
            } finally {
                building = false
            }
        }
    }

    Box(modifier = Modifier.fillMaxSize()) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(
                "عکس سفارشی",
                fontWeight = FontWeight.Bold,
                fontSize = 22.sp,
            )
            Text(
                if (multiPhotoEnabled) {
                    "پرامپتت رو بنویس؛ می‌تونی تا ۴ عکس بدی تا بر اساس همونا بسازه یا ویرایش کنه، اگه عکس ندی از صفر می‌سازه."
                } else {
                    "پرامپتت رو بنویس؛ می‌تونی یک عکس بدی تا بر اساس همون بسازه یا ویرایش کنه، اگه عکس ندی از صفر می‌سازه."
                },
                fontSize = 13.sp,
                color = themed(Color.Gray, Color(0xFFAAB4C4)),
            )
            // v25: باکس انتخاب عکس (اختیاری) — تا ۴ عکس فقط در همین
            // بخش؛ پیش‌نمایش هر عکس با دکمه‌ی حذف خودش و امکان افزودن
            // عکس دیگر تا سقف ۴.
            if (picked.isEmpty()) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(120.dp)
                        .dashedBorder(themed(Color(0xFFCBD5E1), Color(0xFF4A5568)))
                        .clickable { showPicker = true },
                    contentAlignment = Alignment.Center,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(
                            "+ انتخاب عکس (اختیاری)",
                            fontSize = 14.sp,
                            color = themed(Color.Gray, Color(0xFFAAB4C4)),
                        )
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            if (multiPhotoEnabled) {
                                "تا ۴ عکس می‌تونی انتخاب کنی"
                            } else {
                                "یک عکس می‌تونی انتخاب کنی"
                            },
                            fontSize = 12.sp,
                            color = themed(Color.Gray, Color(0xFFAAB4C4)),
                        )
                    }
                }
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        if (multiPhotoEnabled) {
                            "${toPersianDigits(picked.size)} از ${toPersianDigits(maxPhotos)} عکس انتخاب شده"
                        } else {
                            "یک عکس انتخاب شده"
                        },
                        fontSize = 13.sp,
                        color = themed(Color.Gray, Color(0xFFAAB4C4)),
                    )
                    picked.chunked(2).forEach { rowUris ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            rowUris.forEach { uri ->
                                Box(modifier = Modifier.weight(1f)) {
                                    AsyncImage(
                                        model = uri,
                                        contentDescription = null,
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .aspectRatio(4f / 3f)
                                            .clip(RoundedCornerShape(16.dp)),
                                        contentScale = ContentScale.Crop,
                                    )
                                    IconButton(
                                        onClick = { picked = picked - uri },
                                        modifier = Modifier.align(Alignment.TopStart).padding(4.dp),
                                    ) {
                                        Icon(
                                            Icons.Rounded.Close,
                                            contentDescription = "حذف این عکس",
                                            tint = Color.White,
                                        )
                                    }
                                }
                            }
                            if (rowUris.size == 1) {
                                Spacer(modifier = Modifier.weight(1f))
                            }
                        }
                    }
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        if (multiPhotoEnabled && picked.size < maxPhotos) {
                            TextButton(onClick = { showPicker = true }) {
                                Text("+ افزودن عکس دیگر (تا ۴ عکس)")
                            }
                        } else if (multiPhotoEnabled) {
                            Text(
                                "حداکثر ۴ عکس انتخاب شده",
                                fontSize = 13.sp,
                                color = themed(Color.Gray, Color(0xFFAAB4C4)),
                            )
                        } else {
                            TextButton(onClick = { showPicker = true }) {
                                Text("تغییر عکس")
                            }
                        }
                        Spacer(modifier = Modifier.weight(1f))
                        TextButton(onClick = { picked = emptyList() }) {
                            Text("حذف همه")
                        }
                    }
                }
            }
            // باکس پرامپت + شمارنده‌ی ۵۰۰ کاراکتر + خطای درون‌خطی.
            Column {
                OutlinedTextField(
                    value = prompt,
                    onValueChange = {
                        if (it.length <= CUSTOM_PROMPT_MAX_CHARS) {
                            prompt = it
                            inlineError = null
                        }
                    },
                    placeholder = {
                        Text("مثلاً: من تو پاریس، کنار برج ایفل، موقع غروب...")
                    },
                    minLines = 4,
                    maxLines = 6,
                    shape = RoundedCornerShape(16.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(
                    modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (inlineError != null) {
                        Text(
                            inlineError!!,
                            color = Color(0xFFDC2626),
                            fontSize = 13.sp,
                            modifier = Modifier.weight(1f),
                        )
                    } else {
                        Spacer(modifier = Modifier.weight(1f))
                    }
                    Text(
                        "${toPersianDigits(prompt.length)}/${toPersianDigits(CUSTOM_PROMPT_MAX_CHARS)}",
                        fontSize = 12.sp,
                        color = themed(Color.Gray, Color(0xFFAAB4C4)),
                    )
                }
            }
            // v23: «بهبود پرامپت» — فقط با تنظیم روشن سرور؛ رایگان
            // است (بدون سکه). دو کارت پیشنهاد می‌آید و فقط با ضربه‌ی
            // خود کاربر جای پرامپتش می‌نشیند؛ «همین خوبه» یعنی هیچ
            // تغییری نمی‌کند.
            if (improveEnabled) {
                Column {
                    OutlinedButton(
                        onClick = { improvePrompt() },
                        enabled = !improving && !building && !isWorking,
                        shape = RoundedCornerShape(50),
                    ) {
                        if (improving) {
                            CircularProgressIndicator(
                                strokeWidth = 2.dp,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text("در حال بهبود...")
                        } else {
                            Icon(
                                Icons.Rounded.AutoAwesome,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text("بهبود پرامپت")
                        }
                    }
                    val sugg = suggestions
                    if (sugg != null) {
                        AlertDialog(
                            onDismissRequest = { suggestions = null },
                            title = { Text("بهبود پرامپت") },
                            text = {
                                Column(
                                    modifier = Modifier.verticalScroll(rememberScrollState()),
                                    verticalArrangement = Arrangement.spacedBy(10.dp),
                                ) {
                                    Text(
                                        "یکی رو انتخاب کن",
                                        fontSize = 12.sp,
                                        color = themed(Color.Gray, Color(0xFFAAB4C4)),
                                    )
                                    // گزینه اول: پرامپت خود کاربر، هم‌شکل بقیه
                                    Card(
                                        shape = RoundedCornerShape(14.dp),
                                        colors = CardDefaults.cardColors(
                                            containerColor = themed(Color.White, Color(0xFF243247)),
                                        ),
                                        modifier = Modifier.fillMaxWidth()
                                            .border(
                                                if (selectedSuggestion == 0) 2.dp else 1.dp,
                                                if (selectedSuggestion == 0) Color(0xFFF59E0B)
                                                else themed(Color(0xFFD9DEE7), Color(0xFF3A4A63)),
                                                RoundedCornerShape(14.dp),
                                            )
                                            .clickable { selectedSuggestion = 0 },
                                    ) {
                                        Column(modifier = Modifier.padding(12.dp)) {
                                            Text("✍️ پرامپت خودم", fontWeight = FontWeight.Bold, fontSize = 13.sp)
                                            Spacer(modifier = Modifier.height(6.dp))
                                            Text(prompt, fontSize = 12.sp)
                                        }
                                    }
                                    sugg.forEachIndexed { idx, sg ->
                                        val sel = selectedSuggestion == idx + 1
                                        Card(
                                            shape = RoundedCornerShape(14.dp),
                                            colors = CardDefaults.cardColors(
                                                containerColor = themed(Color.White, Color(0xFF243247)),
                                            ),
                                            modifier = Modifier.fillMaxWidth()
                                                .border(
                                                    if (sel) 2.dp else 1.dp,
                                                    if (sel) Color(0xFFF59E0B)
                                                    else themed(Color(0xFFD9DEE7), Color(0xFF3A4A63)),
                                                    RoundedCornerShape(14.dp),
                                                )
                                                .clickable { selectedSuggestion = idx + 1 },
                                        ) {
                                            Column(modifier = Modifier.padding(12.dp)) {
                                                Text(
                                                    "💡 پیشنهاد ${toPersianDigits(idx + 1)}",
                                                    fontWeight = FontWeight.Bold,
                                                    fontSize = 13.sp,
                                                )
                                                if (sg.fa.isNotBlank()) {
                                                    Spacer(modifier = Modifier.height(6.dp))
                                                    Text(sg.fa, fontSize = 12.sp)
                                                }
                                                Spacer(modifier = Modifier.height(6.dp))
                                                Text(
                                                    sg.en,
                                                    fontSize = 11.sp,
                                                    color = themed(Color.Gray, Color(0xFFAAB4C4)),
                                                )
                                            }
                                        }
                                    }
                                }
                            },
                            confirmButton = {
                                Button(onClick = {
                                    if (selectedSuggestion > 0) {
                                        prompt = sugg[selectedSuggestion - 1].en
                                            .take(CUSTOM_PROMPT_MAX_CHARS)
                                        inlineError = null
                                    }
                                    suggestions = null
                                }) { Text("انتخاب") }
                            },
                            dismissButton = {
                                TextButton(onClick = { suggestions = null }) { Text("بستن") }
                            },
                        )
                    }
                }
            }
            // تاریخچه‌ی پرامپت‌ها — ردیف افقی اسکرول‌شونده؛ بزن می‌رود تو باکس.
            if (history.isNotEmpty()) {
                Column {
                    Text(
                        "پرامپت‌های قبلی",
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp,
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(history) { p ->
                            val label = if (p.length > 30) p.take(30) + "..." else p
                            Box(
                                modifier = Modifier
                                    .background(
                                        themed(Color(0xFFF1F3F5), Color(0xFF243247)),
                                        RoundedCornerShape(28.dp),
                                    )
                                    .clickable {
                                        prompt = p.take(CUSTOM_PROMPT_MAX_CHARS)
                                        inlineError = null
                                    }
                                    .padding(horizontal = 18.dp, vertical = 10.dp),
                            ) {
                                Text(
                                    label,
                                    fontSize = 14.sp,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
            }
            if (building || isWorking) {
                // باکس «در حال ساخت» — مثل صفحه‌ی ساخت دنیا.
                Card(
                    shape = RoundedCornerShape(28.dp),
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF1E293B)),
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth().padding(16.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Text(
                            "در حال ساخت...",
                            color = Color.White,
                            fontWeight = FontWeight.Bold,
                            fontSize = 16.sp,
                        )
                        Spacer(modifier = Modifier.height(12.dp))
                        CircularProgressIndicator(color = Color.White)
                        Spacer(modifier = Modifier.height(12.dp))
                        Text(
                            "ساخت تصویر معمولاً ۳۰ ثانیه تا ۲ دقیقه طول می‌کشد.",
                            color = Color.White.copy(alpha = 0.8f),
                            fontSize = 14.sp,
                            textAlign = TextAlign.Center,
                        )
                    }
                }
            } else if (insufficient) {
                // حالت سکه‌ی ناکافی (مثل رقیب): پیام + دکمه‌ی بزرگ افزایش سکه.
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(
                        "سکه کافی نداری",
                        fontWeight = FontWeight.Bold,
                        fontSize = 16.sp,
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    Button(
                        onClick = { showPacks = true },
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(50),
                    ) {
                        Text("+ افزایش سکه", fontWeight = FontWeight.Bold)
                    }
                    Text(
                        "هر ساخت ${toPersianDigits(promptCoins)} سکه",
                        fontSize = 13.sp,
                        color = themed(Color.Gray, Color(0xFFAAB4C4)),
                        modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                        textAlign = TextAlign.Center,
                    )
                }
            } else {
                // دکمه‌ی ساخت — دقیقاً مثل باکس ساخت دنیاها: برچسب +
                // قرص طلاییِ تیره‌ی قیمت؛ بدون قرص هدیه (فقط سکه).
                Button(
                    onClick = { startBuild() },
                    enabled = !building,
                    shape = RoundedCornerShape(50),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("ساخت تصویر", fontWeight = FontWeight.Bold)
                    Spacer(modifier = Modifier.width(8.dp))
                    Box(
                        modifier = Modifier
                            .background(Color(0xFF8A5A00), RoundedCornerShape(24.dp))
                            .padding(horizontal = 10.dp, vertical = 2.dp),
                    ) {
                        Text(
                            "${toPersianDigits(promptCoins)} سکه",
                            color = Color.White,
                            fontSize = 13.sp,
                        )
                    }
                }
            }
            notice?.let {
                Text(
                    it,
                    fontSize = 13.sp,
                    color = themed(Color.Gray, Color(0xFFAAB4C4)),
                    modifier = Modifier.fillMaxWidth(),
                    textAlign = TextAlign.Center,
                )
            }
            // فضای پایین تا دکمه زیر نوار پایین نرود.
            Spacer(modifier = Modifier.height(8.dp))
        }
        SnackbarHost(
            hostState = snackbarHostState,
            modifier = Modifier.align(Alignment.BottomCenter).padding(16.dp),
        )
    }

    // شیت «انتخاب عکس» (مثل صفحه‌ی ساخت دنیا): گالری / دوربین / انصراف.
    if (showPicker) {
        ModalBottomSheet(
            onDismissRequest = { showPicker = false },
            sheetState = sheetState,
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    if (multiPhotoEnabled) "انتخاب عکس (تا ۴ عکس)" else "انتخاب عکس",
                    fontWeight = FontWeight.Bold,
                    fontSize = 18.sp,
                )
                Spacer(modifier = Modifier.height(20.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(32.dp)) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Box(
                            modifier = Modifier
                                .size(72.dp)
                                .background(Color(0xFFE8EEFF), CircleShape)
                                .clickable {
                                    if (multiPhotoEnabled) {
                                        galleryLauncher.launch("image/*")
                                    } else {
                                        singleGalleryLauncher.launch("image/*")
                                    }
                                },
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(
                                Icons.Rounded.Image,
                                contentDescription = null,
                                tint = Color(0xFF2E5BFF),
                                modifier = Modifier.size(32.dp),
                            )
                        }
                        Spacer(modifier = Modifier.height(8.dp))
                        Text("گالری", fontWeight = FontWeight.Bold)
                    }
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Box(
                            modifier = Modifier
                                .size(72.dp)
                                .background(Color(0xFFE8EEFF), CircleShape)
                                .clickable {
                                    if (ContextCompat.checkSelfPermission(
                                            context, Manifest.permission.CAMERA
                                        ) == PackageManager.PERMISSION_GRANTED
                                    ) {
                                        val dir = File(context.cacheDir, "camera").apply { mkdirs() }
                                        val file = File(
                                            dir, "camera_${System.currentTimeMillis()}.jpg"
                                        )
                                        val uri = FileProvider.getUriForFile(
                                            context, "${context.packageName}.fileprovider", file
                                        )
                                        cameraUri = uri
                                        cameraLauncher.launch(uri)
                                    } else {
                                        cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
                                    }
                                },
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(
                                Icons.Rounded.CameraAlt,
                                contentDescription = null,
                                tint = Color(0xFF2E5BFF),
                                modifier = Modifier.size(32.dp),
                            )
                        }
                        Spacer(modifier = Modifier.height(8.dp))
                        Text("دوربین", fontWeight = FontWeight.Bold)
                    }
                }
                Spacer(modifier = Modifier.height(20.dp))
                TextButton(onClick = { showPicker = false }) {
                    Text("انصراف")
                }
                Spacer(modifier = Modifier.height(16.dp))
            }
        }
    }

    // شیت بسته‌های سکه (همان شیت صفحه‌ی ساخت).
    if (showPacks) {
        PacksSheet(
            onDismiss = { showPacks = false },
            onPurchased = { refreshBalance(); notice = "سکه‌ها اضافه شد" },
            onError = { showSnack(UserError(it, false)) },
            onLogin = onLogin,
            onGift = { g -> if (g > 0) notice = "$g سکه هدیه به حسابت اضافه شد" },
        )
    }
}
