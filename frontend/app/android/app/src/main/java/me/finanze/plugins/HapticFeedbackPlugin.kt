package me.finanze.plugins

import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import androidx.core.view.HapticFeedbackConstantsCompat
import androidx.core.view.ViewCompat
import com.getcapacitor.JSObject
import com.getcapacitor.Plugin
import com.getcapacitor.PluginCall
import com.getcapacitor.PluginMethod
import com.getcapacitor.annotation.CapacitorPlugin

@CapacitorPlugin(name = "HapticFeedback")
class HapticFeedbackPlugin : Plugin() {

    // ViewCompat swaps the constants an older Android lacks for the closest one it has
    private val constants = mapOf(
        "selection" to HapticFeedbackConstantsCompat.SEGMENT_TICK,
        "tick" to HapticFeedbackConstantsCompat.SEGMENT_FREQUENT_TICK,
        "toggleOn" to HapticFeedbackConstantsCompat.TOGGLE_ON,
        "toggleOff" to HapticFeedbackConstantsCompat.TOGGLE_OFF,
        "light" to HapticFeedbackConstantsCompat.CONTEXT_CLICK,
        "grab" to HapticFeedbackConstantsCompat.CLOCK_TICK,
        "limit" to HapticFeedbackConstantsCompat.CONTEXT_CLICK,
        "lift" to HapticFeedbackConstantsCompat.DRAG_START,
        "drop" to HapticFeedbackConstantsCompat.GESTURE_END,
        "success" to HapticFeedbackConstantsCompat.CONFIRM,
        "error" to HapticFeedbackConstantsCompat.REJECT,
    )

    @PluginMethod
    fun isSupported(call: PluginCall) {
        call.resolve(JSObject().put("supported", hasOwnEffects()))
    }

    // Phones without effects of their own imitate them with plain buzzes of the motor
    private fun hasOwnEffects(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return false
        val vibrator = context.getSystemService(Vibrator::class.java) ?: return false

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val support = vibrator.areAllEffectsSupported(
                VibrationEffect.EFFECT_TICK,
                VibrationEffect.EFFECT_CLICK,
            )
            if (support != Vibrator.VIBRATION_EFFECT_SUPPORT_UNKNOWN) {
                return support == Vibrator.VIBRATION_EFFECT_SUPPORT_YES
            }
        }
        return vibrator.hasAmplitudeControl()
    }

    @PluginMethod
    fun prepare(call: PluginCall) {
        call.resolve()
    }

    @PluginMethod
    fun perform(call: PluginCall) {
        val constant = constants[call.getString("type")]
        if (constant == null) {
            call.reject("Unknown haptic feedback type")
            return
        }

        bridge.executeOnMainThread {
            ViewCompat.performHapticFeedback(bridge.webView, constant)
            call.resolve()
        }
    }
}
