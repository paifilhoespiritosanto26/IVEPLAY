package com.ive.play

import java.util.concurrent.atomic.AtomicInteger
import org.json.JSONObject

object Fixture {
    const val id = "11111111111111111111111111111111"
    const val mac = "02:00:00:00:00:01"
    const val start = 1800000000L
    const val trialEnd = start + 3 * 86400
    const val listEnd = start + 30 * 86400
    @Volatile var now = start
    @Volatile var paid = false
    @Volatile var blocked = false
    @Volatile var denyChannels = false
    val unexpected = AtomicInteger()
    val channels = AtomicInteger()
    val reads = AtomicInteger()
    val commercial = AtomicInteger()
    fun respond(path: String, method: String, data: JSONObject?): JSONObject {
        val isPaid = when {
            path == "/api/device/portal-config" && method == "GET" -> return JSONObject()
            path == "/api/device/$id" && method == "GET" -> { reads.incrementAndGet(); paid }
            path == "/api/commercial/mac/device-status" && method == "POST" &&
                data?.optString("installation_id") == id -> { commercial.incrementAndGet(); paid }
            else -> { unexpected.incrementAndGet(); error("Unexpected operation") }
        }
        val end = if (isPaid) trialEnd + 90*86400 else trialEnd
        return JSONObject().put("mac",mac).put("app","original").put("server_time",now)
            .put("active",now < end && !blocked).put("blocked",blocked)
            .put("expires_at",end).put("license_kind",if(isPaid) "paid" else "trial")
            .put("trial_available",false).put("recovery_pending",false)
    }
    fun download(link:String):String {
        if (!link.contains("action=get_live_streams")) return "[]"
        if (link != "https://fixture.invalid/player_api.php?username=demo&password=sample&action=get_live_streams") {
            unexpected.incrementAndGet()
            error("Wrong list")
        }
        channels.incrementAndGet()
        return if(denyChannels) "[]" else """[{"name":"Demo","stream_id":"1","category_id":"Demo"}]"""
    }
}
