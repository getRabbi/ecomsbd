package com.ecomsbd.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.util.Log
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

/**
 * MethodChannel `ecomsbd/push`: a push that arrives while the app is open.
 *
 * FCM draws notification messages itself only in the background. In the
 * foreground Dart gets them from `onMessage` (`foreground_push.dart`) and asks
 * this side to post one, on the channel FCM uses for background pushes: the app
 * names no `default_notification_channel_id`, so that is FCM's fallback channel,
 * and one set of channel settings covers both. A tap opens [MainActivity], which
 * hands the push data back to Dart (`tapped`, or `initialTap` after a cold start).
 */
class PushChannel private constructor(
    private val channel: MethodChannel,
    private val context: Context,
    private var initial: Map<String, String>?,
) {
    /** The seller tapped a notification this channel posted; the app is running. */
    fun tapped(data: Map<String, String>) {
        channel.invokeMethod("tapped", data)
    }

    private fun onCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "show" -> result.success(show(call))
            "initialTap" -> {
                result.success(initial)
                initial = null
            }
            else -> result.notImplemented()
        }
    }

    private fun show(call: MethodCall): Boolean {
        val title = call.argument<String>("title")?.trim().orEmpty()
        if (title.isEmpty()) return false
        val body = call.argument<String>("body").orEmpty()
        val data = call.argument<Map<String, Any?>>("data").orEmpty()
            .mapNotNull { (key, value) -> (value as? String)?.let { key to it } }
            .toMap()
        val key = call.argument<String>("id")?.takeIf { it.isNotEmpty() }
            ?: "$title\n$body\n${System.currentTimeMillis()}"
        val id = key.hashCode()
        ensureChannel(context)
        val manager = context.getSystemService(NotificationManager::class.java) ?: return false
        val open = PendingIntent.getActivity(
            context,
            id,
            Intent(context, MainActivity::class.java)
                .putExtra(EXTRA_DATA, Bundle().apply { data.forEach { (k, v) -> putString(k, v) } })
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(context, CHANNEL)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(context)
        }
        val notification = builder
            .setSmallIcon(R.drawable.ic_stat_ecomsbd)
            .setColor(context.getColor(R.color.ecomsbd_notification))
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(Notification.BigTextStyle().bigText(body))
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        return try {
            manager.notify(TAG, id, notification)
            true
        } catch (error: SecurityException) {
            // POST_NOTIFICATIONS not granted: the alert is still in the notification centre.
            Log.w(TAG, "foreground push not shown: notifications are off")
            false
        }
    }

    companion object {
        const val NAME = "ecomsbd/push"

        /** FCM's own channel for notification messages when the app names none. */
        const val CHANNEL = "fcm_fallback_notification_channel"
        const val EXTRA_DATA = "com.ecomsbd.app.push.DATA"
        private const val TAG = "EcomsbdPush"

        /** [launch] is the activity's start intent: a tap that cold-started the app. */
        fun register(engine: FlutterEngine, context: Context, launch: Intent?): PushChannel {
            val channel = MethodChannel(engine.dartExecutor.binaryMessenger, NAME)
            val push = PushChannel(channel, context, dataOf(launch))
            channel.setMethodCallHandler(push::onCall)
            return push
        }

        /** The push data a tap on one of our notifications carries, if [intent] is one. */
        fun dataOf(intent: Intent?): Map<String, String>? {
            val bundle = intent?.getBundleExtra(EXTRA_DATA) ?: return null
            return bundle.keySet().mapNotNull { key -> bundle.getString(key)?.let { key to it } }.toMap()
        }

        /**
         * Creates the channel the way FCM does (same id, label resource and
         * importance), so whichever side creates it first, it is one channel.
         */
        fun ensureChannel(context: Context) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
            val manager = context.getSystemService(NotificationManager::class.java) ?: return
            if (manager.getNotificationChannel(CHANNEL) != null) return
            val label = context.resources.getIdentifier(
                "fcm_fallback_notification_channel_label",
                "string",
                context.packageName,
            )
            val name = if (label != 0) context.getString(label) else "Miscellaneous"
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, name, NotificationManager.IMPORTANCE_DEFAULT),
            )
        }
    }
}
