package com.khimaros.mimic

import android.app.Activity
import android.content.Context
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.view.View
import android.view.WindowInsetsController
import android.widget.Button
import android.widget.RadioButton
import android.widget.Switch
import android.widget.TextView

// runtime Material You dynamic color palette (API 31+) with dark OLED / light
// fallbacks on API 26..30. uses only built-in platform android.R.color tokens
// so the apk keeps zero external dependencies.
data class Palette(
    val isDark: Boolean,
    val bg: Int,
    val surface: Int,
    val codeBg: Int,
    val fg: Int,
    val muted: Int,
    val border: Int,
    val borderStrong: Int,
    val accent: Int,
    val onAccent: Int,
    val ok: Int,
    val warn: Int,
    val err: Int,
    val scrim: Int,
) {
    fun applySystemBars(activity: Activity) {
        val win = activity.window
        win.statusBarColor = bg
        win.navigationBarColor = surface
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val ctrl = win.insetsController ?: return
            val flags = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or
                WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            ctrl.setSystemBarsAppearance(if (isDark) 0 else flags, flags)
        } else {
            @Suppress("DEPRECATION")
            val vis = win.decorView.systemUiVisibility
            @Suppress("DEPRECATION")
            val lightFlags = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or
                View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
            @Suppress("DEPRECATION")
            win.decorView.systemUiVisibility = if (isDark) vis and lightFlags.inv() else vis or lightFlags
        }
    }

    fun styleCard(view: View) {
        view.background = roundedBox(view.context, surface, border, CARD_RADIUS_DP)
    }

    fun styleCode(view: View) {
        view.background = roundedBox(view.context, codeBg, border, CONTROL_RADIUS_DP)
    }

    fun styleButton(button: Button, primary: Boolean = false, compact: Boolean = false) {
        val ctx = button.context
        val fill = if (primary) accent else surface
        val stroke = if (primary) accent else borderStrong
        button.background = roundedBox(ctx, fill, stroke, CONTROL_RADIUS_DP)
        button.setTextColor(if (primary) onAccent else fg)
        button.typeface = if (primary) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
        button.isAllCaps = false
        button.stateListAnimator = null
        val ph = dp(ctx, if (compact) BTN_COMPACT_H_DP else BTN_PAD_H_DP)
        val pv = dp(ctx, if (compact) BTN_COMPACT_V_DP else BTN_PAD_V_DP)
        button.setPadding(ph, pv, ph, pv)
        button.minHeight = dp(ctx, if (compact) BTN_COMPACT_MIN_H_DP else BTN_MIN_H_DP)
        button.minimumHeight = button.minHeight
        button.minWidth = 0
        button.minimumWidth = 0
    }

    fun styleSwitch(sw: Switch) {
        sw.setTextColor(fg)
        sw.thumbTintList = ColorStateList(
            arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()),
            intArrayOf(accent, muted),
        )
        sw.trackTintList = ColorStateList(
            arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()),
            intArrayOf(withAlpha(accent, TRACK_ALPHA), borderStrong),
        )
    }

    fun styleRadio(rb: RadioButton) {
        rb.setTextColor(fg)
        rb.buttonTintList = ColorStateList(
            arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()),
            intArrayOf(accent, muted),
        )
    }

    fun styleMainControls(activity: Activity) {
        applySystemBars(activity)
        for (id in PRIMARY_BUTTONS) {
            activity.findViewById<Button>(id)?.let { styleButton(it, primary = true) }
        }
        for (id in SECONDARY_BUTTONS) {
            activity.findViewById<Button>(id)?.let { styleButton(it, primary = false) }
        }
        for (id in COMPACT_BUTTONS) {
            activity.findViewById<Button>(id)?.let { styleButton(it, primary = false, compact = true) }
        }
        for (id in SWITCH_IDS) {
            activity.findViewById<Switch>(id)?.let { styleSwitch(it) }
        }
        for (id in TAB_IDS) {
            activity.findViewById<Button>(id)?.apply {
                isAllCaps = false
                stateListAnimator = null
            }
        }
    }

    fun stylePrompt(root: View) {
        root.setBackgroundColor(scrim)
        root.findViewById<View>(R.id.prompt_card)?.let { styleCard(it) }
        root.findViewById<TextView>(R.id.prompt_title)?.setTextColor(fg)
        root.findViewById<TextView>(R.id.prompt_text)?.setTextColor(accent)
        for (id in PROMPT_RADIOS) {
            root.findViewById<RadioButton>(id)?.let { styleRadio(it) }
        }
        root.findViewById<Button>(R.id.prompt_deny)?.let { styleButton(it, primary = false) }
        root.findViewById<Button>(R.id.prompt_allow)?.let { styleButton(it, primary = true) }
    }

    companion object {
        private const val CARD_RADIUS_DP = 14f
        private const val CONTROL_RADIUS_DP = 9f
        private const val BORDER_DP = 1
        private const val BTN_PAD_H_DP = 16
        private const val BTN_PAD_V_DP = 10
        private const val BTN_MIN_H_DP = 40
        private const val BTN_COMPACT_H_DP = 10
        private const val BTN_COMPACT_V_DP = 6
        private const val BTN_COMPACT_MIN_H_DP = 34
        private const val TRACK_ALPHA = 96

        private val PRIMARY_BUTTONS = intArrayOf(R.id.start_pairing)
        private val SECONDARY_BUTTONS = intArrayOf(
            R.id.open_settings,
            R.id.grant_overlay,
            R.id.legacy_token,
            R.id.clear_paired,
        )
        private val COMPACT_BUTTONS = intArrayOf(R.id.copy_address)
        private val SWITCH_IDS = intArrayOf(
            R.id.sw_auth,
            R.id.sw_approval,
            R.id.sw_boot,
            R.id.sw_master,
            R.id.sw_intents,
            R.id.sw_http,
            R.id.sw_mcp,
        )
        private val TAB_IDS = intArrayOf(R.id.tab_general, R.id.tab_surfaces, R.id.tab_clients)
        private val PROMPT_RADIOS = intArrayOf(R.id.scope_once, R.id.scope_this_app, R.id.scope_all)

        fun of(ctx: Context): Palette {
            val night = ctx.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
            val isDark = night == Configuration.UI_MODE_NIGHT_YES
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                return if (isDark) dynamicDark(ctx) else dynamicLight(ctx)
            }
            return Palette(
                isDark = isDark,
                bg = ctx.getColor(R.color.bg),
                surface = ctx.getColor(R.color.surface),
                codeBg = ctx.getColor(R.color.code_bg),
                fg = ctx.getColor(R.color.fg),
                muted = ctx.getColor(R.color.muted),
                border = ctx.getColor(R.color.border),
                borderStrong = ctx.getColor(R.color.border_strong),
                accent = ctx.getColor(R.color.accent),
                onAccent = ctx.getColor(R.color.on_accent),
                ok = ctx.getColor(R.color.ok),
                warn = ctx.getColor(R.color.warn),
                err = ctx.getColor(R.color.err),
                scrim = ctx.getColor(R.color.scrim),
            )
        }

        private fun dynamicDark(ctx: Context): Palette = Palette(
            isDark = true,
            bg = 0xFF09090B.toInt(),
            surface = ctx.getColor(android.R.color.system_neutral1_900),
            codeBg = 0xFF0C0C0F.toInt(),
            fg = ctx.getColor(android.R.color.system_neutral1_50),
            muted = ctx.getColor(android.R.color.system_neutral2_300),
            border = ctx.getColor(android.R.color.system_neutral1_800),
            borderStrong = ctx.getColor(android.R.color.system_neutral2_600),
            accent = ctx.getColor(android.R.color.system_accent1_200),
            onAccent = ctx.getColor(android.R.color.system_accent1_800),
            ok = ctx.getColor(android.R.color.system_accent1_200),
            warn = 0xFFFBBF24.toInt(),
            err = 0xFFF87171.toInt(),
            scrim = 0xCC09090B.toInt(),
        )

        private fun dynamicLight(ctx: Context): Palette = Palette(
            isDark = false,
            bg = ctx.getColor(android.R.color.system_neutral1_10),
            surface = ctx.getColor(android.R.color.system_neutral1_50),
            codeBg = ctx.getColor(android.R.color.system_neutral1_100),
            fg = ctx.getColor(android.R.color.system_neutral1_900),
            muted = ctx.getColor(android.R.color.system_neutral2_600),
            border = ctx.getColor(android.R.color.system_neutral2_200),
            borderStrong = ctx.getColor(android.R.color.system_neutral2_400),
            accent = ctx.getColor(android.R.color.system_accent1_600),
            onAccent = ctx.getColor(android.R.color.system_neutral1_0),
            ok = ctx.getColor(android.R.color.system_accent1_600),
            warn = 0xFFB45309.toInt(),
            err = 0xFFB91C1C.toInt(),
            scrim = 0xB3111113.toInt(),
        )

        private fun roundedBox(ctx: Context, fill: Int, stroke: Int, radiusDp: Float): GradientDrawable =
            GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                setColor(fill)
                setStroke(dp(ctx, BORDER_DP), stroke)
                cornerRadius = radiusDp * ctx.resources.displayMetrics.density
            }

        private fun withAlpha(color: Int, alpha: Int): Int =
            Color.argb(alpha, Color.red(color), Color.green(color), Color.blue(color))

        private fun dp(ctx: Context, value: Int): Int =
            (value * ctx.resources.displayMetrics.density).toInt().coerceAtLeast(1)
    }
}
