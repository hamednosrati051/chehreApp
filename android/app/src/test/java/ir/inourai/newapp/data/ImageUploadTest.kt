package ir.inourai.newapp.data

import org.junit.Assert.assertEquals
import org.junit.Test

class ImageUploadTest {

    @Test
    fun scaledDimensions_capsLargestSideAndKeepsRatio() {
        assertEquals(1600 to 1200, scaledUploadDimensions(4000, 3000))
        assertEquals(1200 to 1600, scaledUploadDimensions(3000, 4000))
        assertEquals(1600 to 900, scaledUploadDimensions(3840, 2160))
    }

    @Test
    fun scaledDimensions_smallImageUnchanged() {
        assertEquals(1024 to 768, scaledUploadDimensions(1024, 768))
        assertEquals(1600 to 1600, scaledUploadDimensions(1600, 1600))
    }

    @Test
    fun uploadLimits_matchOrderedValues() {
        assertEquals(1600, MAX_UPLOAD_IMAGE_DIMENSION)
        assertEquals(1024 * 1024, TARGET_UPLOAD_IMAGE_BYTES)
        assertEquals(120L, UPLOAD_TIMEOUT_SECONDS)
    }
}
