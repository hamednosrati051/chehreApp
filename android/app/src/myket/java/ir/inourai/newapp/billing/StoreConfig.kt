package ir.inourai.newapp.billing

/** ثابت‌های استور برای فلِیور مایکت — پکیج اپ مایکت + اکشن bind سرویس پرداختش
 *  (دقیقاً مطابق مستندات مایکت: ir.mservices.market.InAppBillingService.BIND).
 *  همتای همین فایل در src/bazaar مقادیر بازار را دارد؛ کد مشترک (Billing)
 *  فقط همین دو مقدار را می‌خواند. BuildConfig ساخته نمی‌شود. */
object StoreConfig {
    const val MARKET_PACKAGE = "ir.mservices.market"
    const val BILLING_BIND_ACTION = "ir.mservices.market.InAppBillingService.BIND"
    // v16: شناسه‌ی استور همین فلِیور که در لاگین/ثبت‌نام به سرور فرستاده می‌شود.
    const val STORE_ID = "myket"
    // v20: کلید عمومی RSA مایکت — کلید PUBLIC است (از پنل مایکت؛ همان
    // مقداری که بک‌اند با آن امضای خرید مایکت را وریفای می‌کند) و SDK
    // رسمی مایکت (IabHelper) برای اتصال به سرویس پرداخت به آن نیاز دارد.
    // در APK هم هست؛ راز نیست.
    const val MYKET_RSA_PUBLIC_KEY = "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCKtHaafWMTi0CrhIp6fvDnETGsUwHM39LnEgLUCTKSjg86Hye2RWueQAL62nKLnYW/aCL2VLN2r0JKPejOErzEg/SthRiSr9G/zu/CYIHjIShMIo5MDUmFo+7bCoj1g91HOIA+yf3Xk/r5NTTJmAKoTZcikIsTrFE7n/+VMO1mbQIDAQAB"
}
