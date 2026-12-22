package ir.tapgame.cryptoscanner;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.util.Log;

/**
 * سرویس پیش‌زمینه «پایش پس‌زمینه»: پردازه را زنده و پردازنده را بیدار نگه می‌دارد و
 * موتور اسکن را تیک می‌زند. مصرف باتری دارد و برخی سازندگان گوشی باز هم آن را می‌بندند.
 */
public class ScanService extends Service {
    private static final String CHANNEL = "background";
    private static final String STOP = "ir.tapgame.cryptoscanner.STOP";
    private static final int ID = 1;
    private static final long TICK_MS = 15000;

    private static boolean running;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private PowerManager.WakeLock wakeLock;
    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            Engine.run("window.onTick && window.onTick()");
            handler.postDelayed(this, TICK_MS);
        }
    };

    static void start(Context context) {
        Intent intent = new Intent(context, ScanService.class);
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                context.startForegroundService(intent);
            } else {
                context.startService(intent);
            }
        } catch (RuntimeException error) {
            Log.w("ScanService", "start failed", error);
        }
    }

    static void status(Context context, String text) {
        if (running) {
            NotificationManager manager =
                    (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
            manager.notify(ID, notification(context, text));
        }
    }

    private static Notification notification(Context context, String text) {
        PendingIntent open = PendingIntent.getActivity(context, 0,
                new Intent(context, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(context, 1,
                new Intent(context, ScanService.class).setAction(STOP),
                PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(context, CHANNEL)
                : new Notification.Builder(context);
        return builder.setSmallIcon(android.R.drawable.ic_popup_sync)
                .setContentTitle("پایش پس‌زمینه روشن است")
                .setContentText(text)
                .setContentIntent(open)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .addAction(new Notification.Action.Builder(
                        android.R.drawable.ic_menu_close_clear_cancel, "توقف", stop).build())
                .build();
    }

    @Override
    public void onCreate() {
        super.onCreate();
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager manager =
                    (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            manager.createNotificationChannel(new NotificationChannel(
                    CHANNEL, "پایش پس‌زمینه", NotificationManager.IMPORTANCE_LOW));
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && STOP.equals(intent.getAction())) {
            Engine.saveBackground(this, false);
        }
        try {
            // باید حتی هنگام توقف هم پس از startForegroundService صدا زده شود
            Notification first = notification(this, "در حال پایش بازار");
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(ID, first, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else {
                startForeground(ID, first);
            }
        } catch (RuntimeException error) {
            Log.w("ScanService", "foreground not allowed", error);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (!Engine.background(this)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        running = true;
        Engine.web(this);
        if (wakeLock == null) {
            PowerManager power = (PowerManager) getSystemService(Context.POWER_SERVICE);
            wakeLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "cryptoscanner:scan");
            wakeLock.acquire();
        }
        handler.removeCallbacks(tick);
        handler.postDelayed(tick, TICK_MS);
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacks(tick);
        if (wakeLock != null && wakeLock.isHeld()) {
            wakeLock.release();
        }
        wakeLock = null;
        stopForeground(true);
        Engine.destroyIfUnused();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
