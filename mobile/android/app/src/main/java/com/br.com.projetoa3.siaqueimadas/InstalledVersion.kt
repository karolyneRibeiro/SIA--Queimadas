package br.com.projetoa3.siaqueimadas

import android.content.Context
import android.os.Build

internal fun installedVersion(context: Context): Pair<String, Int> {
    @Suppress("DEPRECATION")
    val packageInfo = context.packageManager.getPackageInfo(context.packageName, 0)
    @Suppress("DEPRECATION")
    val code = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
        packageInfo.longVersionCode.toInt()
    } else {
        packageInfo.versionCode
    }
    return (packageInfo.versionName ?: "Versão não informada") to code
}
