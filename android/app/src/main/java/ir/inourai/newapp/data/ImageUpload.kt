package ir.inourai.newapp.data

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.media.ExifInterface
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.math.max
import kotlin.math.roundToInt

/** v25 rebuild: عکس ورودی پیش از آپلود کوچک می‌شود تا آپلود چندعکسی
 *  روی اینترنت کند قطع نشود. سرور برای مدل پولی ورودی را ۱۰۲۴ پیکسل
 *  می‌کند، پس ۱۶۰۰ پیکسل برای حفظ چهره حاشیه‌ی کافی دارد. */
internal const val MAX_UPLOAD_IMAGE_DIMENSION = 1600
internal const val TARGET_UPLOAD_IMAGE_BYTES = 1024 * 1024

internal data class PreparedUploadImage(
    val file: File,
    val temporary: Boolean,
) {
    fun cleanup() {
        if (temporary) {
            try {
                file.delete()
            } catch (_: Exception) {
            }
        }
    }
}

/** ابعاد پس از کوچک‌کردن با حفظ نسبت؛ عکس کوچک‌تر از سقف دست نمی‌خورد. */
internal fun scaledUploadDimensions(
    width: Int,
    height: Int,
    maxDimension: Int = MAX_UPLOAD_IMAGE_DIMENSION,
): Pair<Int, Int> {
    if (width <= 0 || height <= 0) return width to height
    val largest = max(width, height)
    if (largest <= maxDimension) return width to height
    val scale = maxDimension.toFloat() / largest.toFloat()
    return max(1, (width * scale).roundToInt()) to
        max(1, (height * scale).roundToInt())
}

private fun exifMatrix(file: File): Matrix? {
    val orientation = try {
        ExifInterface(file.absolutePath).getAttributeInt(
            ExifInterface.TAG_ORIENTATION,
            ExifInterface.ORIENTATION_NORMAL,
        )
    } catch (_: Exception) {
        return null
    }
    val matrix = Matrix()
    when (orientation) {
        ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> matrix.postScale(-1f, 1f)
        ExifInterface.ORIENTATION_ROTATE_180 -> matrix.postRotate(180f)
        ExifInterface.ORIENTATION_FLIP_VERTICAL -> matrix.postScale(1f, -1f)
        ExifInterface.ORIENTATION_TRANSPOSE -> {
            matrix.postRotate(90f)
            matrix.postScale(-1f, 1f)
        }
        ExifInterface.ORIENTATION_ROTATE_90 -> matrix.postRotate(90f)
        ExifInterface.ORIENTATION_TRANSVERSE -> {
            matrix.postRotate(270f)
            matrix.postScale(-1f, 1f)
        }
        ExifInterface.ORIENTATION_ROTATE_270 -> matrix.postRotate(270f)
        else -> return null
    }
    return matrix
}

/**
 * نسخه‌ی آماده‌ی آپلود را برمی‌گرداند:
 * - عکس حداکثر ۱۶۰۰ پیکسل و حداکثر حدود یک مگابایت، بدون تغییر می‌رود.
 * - عکس بزرگ‌تر با حفظ جهت EXIF و نسبت ابعاد به JPEG تبدیل می‌شود و
 *   کیفیت پله‌ای پایین می‌آید تا به حدود یک مگابایت برسد.
 * - اگر قالب روی گوشی decode نشود (مثل بعضی HEICها) یا نتیجه از اصل
 *   بزرگ‌تر شود، همان فایل اصلی می‌رود تا تبدیل سرور و رفتار قبلی حفظ شود.
 */
internal fun prepareUploadImage(file: File): PreparedUploadImage {
    val original = PreparedUploadImage(file, temporary = false)
    if (!file.isFile || file.length() <= 0L) return original

    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    try {
        BitmapFactory.decodeFile(file.absolutePath, bounds)
    } catch (_: Exception) {
        return original
    }
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return original
    if (max(bounds.outWidth, bounds.outHeight) <= MAX_UPLOAD_IMAGE_DIMENSION &&
        file.length() <= TARGET_UPLOAD_IMAGE_BYTES
    ) {
        return original
    }

    var sampleSize = 1
    while (max(bounds.outWidth, bounds.outHeight) / (sampleSize * 2) >=
        MAX_UPLOAD_IMAGE_DIMENSION
    ) {
        sampleSize *= 2
    }

    var bitmap: Bitmap? = null
    var oriented: Bitmap? = null
    var scaled: Bitmap? = null
    var flattened: Bitmap? = null
    try {
        bitmap = BitmapFactory.decodeFile(
            file.absolutePath,
            BitmapFactory.Options().apply {
                inSampleSize = sampleSize
                inPreferredConfig = Bitmap.Config.ARGB_8888
            },
        ) ?: return original

        val matrix = exifMatrix(file)
        oriented = if (matrix == null) {
            bitmap
        } else {
            Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
        }

        val (targetWidth, targetHeight) =
            scaledUploadDimensions(oriented.width, oriented.height)
        scaled = if (targetWidth == oriented.width && targetHeight == oriented.height) {
            oriented
        } else {
            Bitmap.createScaledBitmap(oriented, targetWidth, targetHeight, true)
        }

        // JPEG شفافیت ندارد؛ PNG شفاف روی سفید می‌نشیند، نه سیاه.
        flattened = if (scaled.hasAlpha()) {
            Bitmap.createBitmap(scaled.width, scaled.height, Bitmap.Config.ARGB_8888).also {
                val canvas = Canvas(it)
                canvas.drawColor(Color.WHITE)
                canvas.drawBitmap(scaled, 0f, 0f, null)
            }
        } else {
            scaled
        }

        var compressed: ByteArray? = null
        for (quality in intArrayOf(88, 80, 72, 64, 56)) {
            val output = ByteArrayOutputStream()
            if (!flattened.compress(Bitmap.CompressFormat.JPEG, quality, output)) {
                return original
            }
            compressed = output.toByteArray()
            if (compressed.size <= TARGET_UPLOAD_IMAGE_BYTES) break
        }
        val bytes = compressed ?: return original
        if (bytes.size.toLong() >= file.length()) return original

        val temp = try {
            File.createTempFile("upload_", ".jpg", file.parentFile)
        } catch (_: Exception) {
            File.createTempFile("upload_", ".jpg")
        }
        try {
            temp.writeBytes(bytes)
        } catch (e: Exception) {
            try {
                temp.delete()
            } catch (_: Exception) {
            }
            throw e
        }
        return PreparedUploadImage(temp, temporary = true)
    } catch (_: Exception) {
        return original
    } catch (_: OutOfMemoryError) {
        return original
    } finally {
        // هر Bitmap فقط یک بار recycle شود؛ چند مرحله ممکن است همان شیء باشند.
        val seen = HashSet<Int>()
        for (candidate in listOf(flattened, scaled, oriented, bitmap)) {
            if (candidate != null && seen.add(System.identityHashCode(candidate))) {
                try {
                    candidate.recycle()
                } catch (_: Exception) {
                }
            }
        }
    }
}
