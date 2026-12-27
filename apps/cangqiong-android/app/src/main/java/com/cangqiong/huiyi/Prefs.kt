package com.cangqiong.huiyi

import android.content.Context
import android.content.SharedPreferences

/** 本机设置（标题、自定义封面/背景的本地文件路径）。 */
object Prefs {

    const val DEFAULT_TITLE = "苍穹小站 · 绘忆"

    private lateinit var sp: SharedPreferences

    fun init(context: Context) {
        sp = context.applicationContext.getSharedPreferences("cangqiong_web", Context.MODE_PRIVATE)
    }

    var title: String
        get() = sp.getString("title", "").orEmpty()
        set(value) { sp.edit().putString("title", value).apply() }

    var bgPath: String
        get() = sp.getString("bgPath", "").orEmpty()
        set(value) { sp.edit().putString("bgPath", value).apply() }

    var coverPath: String
        get() = sp.getString("coverPath", "").orEmpty()
        set(value) { sp.edit().putString("coverPath", value).apply() }
}
