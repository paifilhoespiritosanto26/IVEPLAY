package com.ive.play

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class RecoveryTest {
    private val inst = InstrumentationRegistry.getInstrumentation()
    private val ctx = inst.targetContext
    private lateinit var prefs: android.content.SharedPreferences
    private val key = ctx.getSharedPreferences("ive_license_v1",Context.MODE_PRIVATE)
    private fun field(o:Any, name:String):Any? = o.javaClass.getDeclaredField(name).apply { isAccessible=true }.get(o)
    private fun ui(f:()->Unit) = inst.runOnMainSync { f() }
    private fun waitFor(label:String, f:()->Boolean) {
        val limit = SystemClock.elapsedRealtime()+35000
        while(SystemClock.elapsedRealtime()<limit) {
            var done=false
            ui { done=f() }
            if(done) return
            SystemClock.sleep(80)
        }
        fail(label)
    }
    private fun open():MainActivity {
        val reads = Fixture.reads.get()
        val a=inst.startActivitySync(Intent(ctx,MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)) as MainActivity
        waitFor("license status not resolved") {
            val c=field(a,"activationController")
            Fixture.reads.get()>reads && (c==null || field(c,"busy")==false)
        }
        return a
    }
    private fun close(a:MainActivity) {
        ui { a.finish() }
        waitFor("activity not destroyed") { a.isDestroyed }
    }
    private fun save(a:MainActivity, expiry:Long, mac:String=Fixture.mac, legacy:Boolean=false) {
        val host="https://fixture.invalid"
        val delivery=if(legacy) null else arrayOf(host,"demo","sample",mac,expiry.toString())
        ui {
            MainActivity::class.java.declaredMethods.single { it.name=="saveLogin" }.apply {
                isAccessible=true
            }.invoke(a,host,"demo","sample",delivery)
        }
        assertTrue(prefs.contains("login_data"))
    }
    private fun expectHome(a:MainActivity) {
        waitFor("saved playlist did not open") {
            field(a,"currentPage")=="Início" && (field(a,"items") as List<*>).isNotEmpty()
        }
    }
    private fun expectClosed(a:MainActivity, hits:Int) {
        inst.waitForIdleSync()
        SystemClock.sleep(600)
        ui {
            assertTrue((field(a,"items") as List<*>).isEmpty())
            assertNotNull(field(a,"activationController"))
        }
        assertEquals(hits,Fixture.channels.get())
    }
    @Test fun threeDaysThenCommercialActivation() {
        assertEquals(PackageManager.PERMISSION_DENIED,ctx.checkSelfPermission("android.permission.INTERNET"))
        key.edit().clear().putString("id",Fixture.id).putString("mac",Fixture.mac).commit()
        val first=open()
        prefs=first.getPreferences(Context.MODE_PRIVATE)
        assertEquals(0,Fixture.channels.get())
        save(first,Fixture.listEnd)
        val encrypted=prefs.getString("login_data",null)
        close(first)
        Fixture.now=Fixture.trialEnd-5
        val trial=open()
        expectClosed(trial,0)
        assertEquals(0,Fixture.channels.get())
        close(trial)
        Fixture.now=Fixture.trialEnd
        val expired=open()
        expectClosed(expired,0)
        assertEquals(encrypted,prefs.getString("login_data",null))

        println("PASS trial expired after 72h, encrypted login unchanged")
        Fixture.now+=60
        val activated=expired
        val ctrl=field(activated,"activationController") as IveActivationController
        fun show(age: Long): android.app.AlertDialog {
            ui {
                ctrl.javaClass.declaredMethods.single { it.name=="showMacQr" }.apply {
                    isAccessible=true
                }.invoke(ctrl,IveMacLinks.PORTAL+"#"+"A".repeat(43),SystemClock.elapsedRealtime()-age)
            }
            return field(ctrl,"qrDialog") as android.app.AlertDialog
        }
        val before=Fixture.reads.get()
        val cancelled=show(0L)
        ui { cancelled.dismiss() }
        val stale=show(294000L)
        waitFor("QR did not expire") { !stale.isShowing }
        SystemClock.sleep(7500)
        assertEquals(before, Fixture.reads.get())
        val dialog=show(0L)
        waitFor("no automatic status read") { Fixture.reads.get()>before }
        inst.waitForIdleSync()
        SystemClock.sleep(500)
        ui { assertTrue(dialog.isShowing) }
        Fixture.paid=true
        expectHome(activated)
        ui { assertFalse(dialog.isShowing) }
        assertEquals(1,Fixture.channels.get())
        assertEquals(encrypted,prefs.getString("login_data",null))
        assertEquals(Fixture.mac,key.getString("mac",null))
        assertTrue(Fixture.reads.get()>=4)
        close(activated)
        println("PASS commercial status restored same list exactly once")
        Fixture.now=Fixture.listEnd
        val ended=open()
        expectClosed(ended,1)
        assertEquals(encrypted,prefs.getString("login_data",null))
        save(ended,Fixture.listEnd+86400,"02:00:00:00:00:02")
        close(ended)
        val other=open()
        expectClosed(other,1)
        save(other,Fixture.listEnd+86400)
        close(other)
        Fixture.blocked=true
        val blocked=open()
        expectClosed(blocked,1)
        close(blocked)
        println("PASS expired list, different MAC and blocked license refused")
        Fixture.blocked=false
        prefs.edit().clear().commit()
        val empty=open()
        expectClosed(empty,1)
        save(empty,Fixture.listEnd,legacy=true)
        close(empty)
        Fixture.denyChannels=true
        val legacy=open()
        waitFor("legacy provider not consulted") { Fixture.channels.get()==2 }
        inst.waitForIdleSync()
        SystemClock.sleep(600)
        ui { assertTrue((field(legacy,"items") as List<*>).isEmpty()) }
        close(legacy)
        assertEquals(0,Fixture.unexpected.get())
        println("PASS no list, legacy refusal, zero writes to services")
    }
}
