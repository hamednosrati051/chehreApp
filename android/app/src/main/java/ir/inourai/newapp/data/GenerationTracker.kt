package ir.inourai.newapp.data

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/**
 * v23: دنبال‌کردن ساختِ در جریان برای دکمه‌ی شناور «در حال ساخت
 * عکس...» روی همه‌ی صفحه‌ها. وقتی ساخت شروع می‌شود (دنیا یا عکس
 * سفارشی) start صدا زده می‌شود و وضعیت همان generation در پس‌زمینه
 * نظرسنجی می‌شود تا کاربر هر صفحه‌ای که باشد، دکمه را ببیند.
 *
 * فقط ساختِ همین اجرای اپ دنبال می‌شود؛ ساختِ اجرای قبلی لازم نیست
 * (نتیجه‌اش در «تصاویر من» هست و نوتیفیکیشن هم جدا کار می‌کند).
 * ساخت تازه جای ساخت قبلی را می‌گیرد (آخرین ساخت ملاک است).
 * آماده/ناموفق چند ثانیه نشان داده می‌شود و بعد خودش می‌رود.
 */
object GenerationTracker {

    sealed interface State {
        val genId: Long

        /** ساخت در جریان است؛ ضربه به دکمه → «تصاویر من». */
        data class Running(override val genId: Long) : State

        /** آماده شد؛ ضربه به دکمه → همان عکس. */
        data class Done(override val genId: Long) : State

        /** ناموفق شد؛ پیام کوتاه و بعد محو می‌شود. */
        data class Failed(override val genId: Long) : State
    }

    private val _state = MutableStateFlow<State?>(null)
    val state: StateFlow<State?> = _state

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var pollJob: Job? = null

    /** ساخت تازه شروع شد؛ نظرسنجی پس‌زمینه از همین‌جا آغاز می‌شود. */
    fun start(genId: Long) {
        pollJob?.cancel()
        _state.value = State.Running(genId)
        pollJob = scope.launch {
            // سقف حدود ۱۵ دقیقه (۳۰۰ بار هر ۳ ثانیه)؛ بیشتر از آن
            // یعنی ساخت گیر کرده و دکمه نباید تا ابد بماند.
            repeat(300) {
                delay(3000)
                val st = try {
                    Api.service.generation(genId)
                } catch (_: Exception) {
                    // خطای گذرای شبکه؛ نظرسنجی ادامه دارد.
                    null
                }
                when (st?.status) {
                    "done" -> {
                        finish(State.Done(genId))
                        return@launch
                    }
                    "failed" -> {
                        finish(State.Failed(genId))
                        return@launch
                    }
                }
            }
            // سقف نظرسنجی تمام شد؛ دکمه بی‌صدا می‌رود.
            if ((_state.value as? State.Running)?.genId == genId) {
                _state.value = null
            }
        }
    }

    /** پیام پایانی چند ثانیه می‌ماند و بعد خودش محو می‌شود؛ اگر در
     *  این فاصله ساخت تازه‌ای شروع شده باشد، آن دست نمی‌خورد. */
    private suspend fun finish(end: State) {
        _state.value = end
        delay(4000)
        if (_state.value == end) {
            _state.value = null
        }
    }

    /** بستن دستی دکمه (ضربه روی پیام آماده/ناموفق). */
    fun dismiss() {
        pollJob?.cancel()
        pollJob = null
        _state.value = null
    }
}
