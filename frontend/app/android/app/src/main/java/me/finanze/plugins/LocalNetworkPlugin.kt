package me.finanze.plugins

import android.Manifest
import android.os.Build
import com.getcapacitor.PermissionState
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin
import com.getcapacitor.annotation.Permission
import com.getcapacitor.annotation.PermissionCallback

private const val LOCAL_NETWORK = "localNetwork"

/** Android 17 blocks every connection to the local network until the user allows it. */
@CapacitorPlugin(
    name = "LocalNetwork",
    permissions = [Permission(alias = LOCAL_NETWORK, strings = [Manifest.permission.ACCESS_LOCAL_NETWORK])]
)
class LocalNetworkPlugin : Plugin() {

    @PluginMethod
    fun requestAccess(call: PluginCall) {
        val needsPermission = Build.VERSION.SDK_INT >= Build.VERSION_CODES.CINNAMON_BUN &&
            getPermissionState(LOCAL_NETWORK) != PermissionState.GRANTED
        if (needsPermission) {
            requestPermissionForAlias(LOCAL_NETWORK, call, "onAccessAnswered")
        } else {
            call.resolve()
        }
    }

    @PermissionCallback
    private fun onAccessAnswered(call: PluginCall) {
        call.resolve()
    }
}
