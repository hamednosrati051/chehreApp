package ir.inourai.newapp.service

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.core.app.NotificationCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import ir.inourai.newapp.MainActivity
import ir.inourai.newapp.R
import ir.inourai.newapp.data.Api
import ir.inourai.newapp.data.DeviceTokenRequest
import ir.inourai.newapp.data.Session
import java.net.HttpURLConnection
import java.net.URL
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/** نمایش اعلان‌های FCM (پیام‌های data-only با title/body از بک‌اند).
 *  سبک نوتیفیکیشن عین GenerationPollService است (آیکون ic_notification)،
 *  ولی کانال جداگانه‌ی "fcm" دارد. همه‌چیز best-effort است و هرگز کرش نمی‌کند.
 *  v24: اگر داده‌ی پیام image_url داشته باشد، عکس دانلود و با
 *  BigPictureStyle نشان داده می‌شود؛ هر خطایی یعنی همان اعلان متنی. */
class FcmService : FirebaseMessagingService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onNewToken(token: String) {
        super.onNewToken(token)
        if (Session.token == null) return
        scope.launch {
            try {
                Api.service.registerDeviceToken(DeviceTokenRequest(token))
            } catch (_: Exception) {
            }
        }
    }

    override fun onMessageReceived(remoteMessage: RemoteMessage) {
        super.onMessageReceived(remoteMessage)
        val title = remoteMessage.data["title"].orEmpty()
        val body = remoteMessage.data["body"].orEmpty()
        if (title.isEmpty() && body.isEmpty()) return
        val imageUrl = remoteMessage.data["image_url"]?.takeIf { it.isNotBlank() }
        if (imageUrl == null) {
            showNotification(title, body, null)
        } else {
            // دانلود عکس بیرون از رشته‌ی اصلی؛ شکستش اعلان متنی است.
            scope.launch {
                showNotification(title, body, downloadBitmap(imageUrl))
            }
        }
    }

    private fun downloadBitmap(url: String): Bitmap? {
        return try {
            val parsed = URL(url)
            if (parsed.protocol != "https" && parsed.protocol != "http") return null
            val conn = parsed.openConnection() as HttpURLConnection
            conn.connectTimeout = 5_000
            conn.readTimeout = 5_000
            conn.instanceFollowRedirects = true
            conn.inputStream.use { BitmapFactory.decodeStream(it) }
        } catch (_: Exception) {
            null
        }
    }

    private fun showNotification(title: String, body: String, bitmap: Bitmap?) {
        try {
            val nm = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
            nm.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_ID,
                    "اعلان‌ها",
                    NotificationManager.IMPORTANCE_DEFAULT,
                ),
            )
            val intent = Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            val pending = PendingIntent.getActivity(
                this, 0, intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val builder = NotificationCompat.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_notification)
                .setContentTitle(title)
                .setContentText(body)
                .setContentIntent(pending)
                .setAutoCancel(true)
            if (bitmap != null) {
                builder
                    .setLargeIcon(bitmap)
                    .setStyle(
                        NotificationCompat.BigPictureStyle()
                            .bigPicture(bitmap)
                            .bigLargeIcon(null as Bitmap?),
                    )
            }
            nm.notify(
                System.currentTimeMillis().toInt(),
                builder.build(),
            )
        } catch (_: Exception) {
        }
    }

    companion object {
        const val CHANNEL_ID = "fcm"
    }
}
