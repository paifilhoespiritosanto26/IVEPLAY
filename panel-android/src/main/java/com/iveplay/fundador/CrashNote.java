package com.iveplay.fundador;

import android.app.Activity;
import android.content.Context;

/** Local only. Never persist exception messages, keys, URLs or customer details. */
final class CrashNote {
    static String code(Throwable error) {
        String place="Android";
        for(int depth=0;depth<6 && error!=null;depth++){
            for(StackTraceElement frame:error.getStackTrace()){
                String name=frame.getClassName();
                if(name.startsWith("com.iveplay.fundador.")){
                    place=name.substring(name.lastIndexOf('.')+1)+":"+frame.getLineNumber();
                    break;
                }
            }
            if(error.getCause()==null||error.getCause()==error)break;
            if(depth<5)error=error.getCause();
        }
        return error.getClass().getSimpleName()+" • "+place;
    }
    static void install(Context c){
        Thread.UncaughtExceptionHandler prior=Thread.getDefaultUncaughtExceptionHandler();
        if(prior==null)return;
        Thread.setDefaultUncaughtExceptionHandler((thread,error)->{
            try{
                if(!(error instanceof VirtualMachineError))
                    c.getSharedPreferences("chef_diag",0).edit().putString("last",code(error)).commit();
            }finally{prior.uncaughtException(thread,error);}
        });
    }
    static void show(Activity a){
        android.content.SharedPreferences p=a.getSharedPreferences("chef_diag",0);
        String last=p.getString("last",null);
        if(last==null)return;
        new android.app.AlertDialog.Builder(a).setTitle("Falha anterior do Chef")
            .setMessage(last).setPositiveButton("Fechar",(d,i)->p.edit().remove("last").apply()).show();
    }
}
