package ir.tapgame.cryptoscanner;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.MutableContextWrapper;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * پوسته اندروید: رابط و موتور در assets/index.html اجرا می‌شود.
 * درخواست‌های شبکه از جاوا انجام می‌شود (بدون محدودیت CORS) و فقط به دامنه‌های مجاز.
 * هیچ سفارش خرید یا فروشی ارسال نمی‌شود.
 * همه متدهای ایستا فقط از رشته اصلی صدا زده می‌شوند.
 */
final class Engine {
    static final String SIGNALS = "signals";
    private static final int MAX_BODY = 8 * 1024 * 1024;
    private static final Set<String> HOSTS = new HashSet<String>(Arrays.asList(
            "data-api.binance.vision", "api.binance.com", "api.exchange.coinbase.com",
            "api.kraken.com", "api.coingecko.com", "api.telegram.org"));
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final ExecutorService POOL = Executors.newFixedThreadPool(4);

    private static WebView web;
    private static MutableContextWrapper context;
    private static MainActivity activity;

    private Engine() {
    }

    static WebView web(Context any) {
        if (web == null) {
            Context app = any.getApplicationContext();
            context = new MutableContextWrapper(app);
            web = new WebView(context);
            web.setBackgroundColor(0xFF0B1020);
            WebSettings settings = web.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setTextZoom(100);
            web.setWebViewClient(new WebViewClient() {
                @Override
                public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    return true; // هیچ صفحه خارجی داخل برنامه باز نمی‌شود
                }
            });
            web.addJavascriptInterface(new Bridge(app), "Native");
            createChannel(app);
            web.loadUrl("file:///android_asset/index.html");
        }
        return web;
    }

    static void attach(MainActivity owner) {
        WebView view = web(owner);
        removeFromParent(view);
        activity = owner;
        context.setBaseContext(owner); // پنجره‌های انتخاب (select) به Activity نیاز دارند
        owner.setContentView(view);
    }

    static void detach(MainActivity owner) {
        if (activity != owner || web == null) {
            return;
        }
        activity = null;
        removeFromParent(web);
        context.setBaseContext(owner.getApplicationContext());
        if (!background(owner)) {
            destroy();
        }
    }

    /** وقتی نه صفحه‌ای باز است و نه پایش پس‌زمینه روشن. */
    static void destroyIfUnused() {
        if (activity == null) {
            destroy();
        }
    }

    private static void destroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
    }

    private static void removeFromParent(WebView view) {
        if (view.getParent() instanceof ViewGroup) {
            ((ViewGroup) view.getParent()).removeView(view);
        }
    }

    static void run(String script) {
        if (web != null) {
            web.evaluateJavascript(script, null);
        }
    }

    private static SharedPreferences prefs(Context any) {
        return any.getSharedPreferences("engine", Context.MODE_PRIVATE);
    }

    static boolean background(Context any) {
        return prefs(any).getBoolean("background", false);
    }

    static void saveBackground(Context any, boolean on) {
        prefs(any).edit().putBoolean("background", on).apply();
    }

    private static void createChannel(Context app) {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager manager =
                    (NotificationManager) app.getSystemService(Context.NOTIFICATION_SERVICE);
            manager.createNotificationChannel(new NotificationChannel(
                    SIGNALS, "سیگنال‌ها", NotificationManager.IMPORTANCE_DEFAULT));
        }
    }

    private static void reply(final String id, final int status, final String body,
                              final String retryAfter) {
        MAIN.post(new Runnable() {
            @Override
            public void run() {
                Engine.run("window.onHttp(" + JSONObject.quote(id) + "," + status + ","
                        + JSONObject.quote(body) + "," + JSONObject.quote(retryAfter) + ")");
            }
        });
    }

    private static void fetch(String id, String address, String apiKey) {
        HttpURLConnection connection = null;
        try {
            URL url = new URL(address);
            if (!"https".equals(url.getProtocol()) || !HOSTS.contains(url.getHost())) {
                reply(id, -1, "host not allowed", "");
                return;
            }
            connection = (HttpURLConnection) url.openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(12000);
            connection.setReadTimeout(15000);
            connection.setRequestProperty("User-Agent", "crypto-scanner/1.2");
            connection.setRequestProperty("Accept", "application/json");
            if (apiKey != null && apiKey.length() > 0 && "api.coingecko.com".equals(url.getHost())) {
                connection.setRequestProperty("x-cg-demo-api-key", apiKey);
            }
            int status = connection.getResponseCode();
            String retry = connection.getHeaderField("Retry-After");
            InputStream stream = status < 400 ? connection.getInputStream()
                    : connection.getErrorStream();
            reply(id, status, read(stream), retry == null ? "" : retry);
        } catch (Exception error) {
            // متن استثنا ممکن است آدرس (و توکن تلگرام) را داشته باشد
            reply(id, -1, error.getClass().getSimpleName(), "");
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private static String read(InputStream stream) throws IOException {
        if (stream == null) {
            return "";
        }
        try (InputStream input = stream) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[16384];
            int count;
            while ((count = input.read(buffer)) > 0) {
                out.write(buffer, 0, count);
                if (out.size() > MAX_BODY) {
                    throw new IOException("response too large");
                }
            }
            return out.toString("UTF-8");
        }
    }

    /** متدهای قابل فراخوانی از JavaScript (روی رشته WebView اجرا می‌شوند). */
    private static final class Bridge {
        private final Context app;

        Bridge(Context app) {
            this.app = app;
        }

        @JavascriptInterface
        public void httpGet(final String id, final String url, final String apiKey) {
            POOL.execute(new Runnable() {
                @Override
                public void run() {
                    fetch(id, url, apiKey);
                }
            });
        }

        /** تایمر بومی؛ تایمرهای JavaScript در پس‌زمینه کند می‌شوند. */
        @JavascriptInterface
        public void sleep(final String id, int millis) {
            MAIN.postDelayed(new Runnable() {
                @Override
                public void run() {
                    Engine.run("window.onWake(" + JSONObject.quote(id) + ")");
                }
            }, Math.max(0, millis));
        }

        @JavascriptInterface
        public boolean isBackground() {
            return background(app);
        }

        @JavascriptInterface
        public void setBackground(final boolean on) {
            saveBackground(app, on);
            MAIN.post(new Runnable() {
                @Override
                public void run() {
                    if (!on) {
                        app.stopService(new Intent(app, ScanService.class));
                        return;
                    }
                    ScanService.start(app);
                    askIgnoreBatteryOptimizations();
                }
            });
        }

        @JavascriptInterface
        public void serviceStatus(final String text) {
            MAIN.post(new Runnable() {
                @Override
                public void run() {
                    ScanService.status(app, text);
                }
            });
        }

        private void askIgnoreBatteryOptimizations() {
            PowerManager power = (PowerManager) app.getSystemService(Context.POWER_SERVICE);
            if (activity == null || power.isIgnoringBatteryOptimizations(app.getPackageName())) {
                return;
            }
            try {
                activity.startActivity(new Intent(
                        Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + app.getPackageName())));
            } catch (RuntimeException ignored) {
                // برخی دستگاه‌ها این صفحه را ندارند؛ کاربر می‌تواند دستی تنظیم کند
            }
        }

        @JavascriptInterface
        public void copy(final String text) {
            MAIN.post(new Runnable() {
                @Override
                public void run() {
                    ClipboardManager clipboard =
                            (ClipboardManager) app.getSystemService(Context.CLIPBOARD_SERVICE);
                    clipboard.setPrimaryClip(ClipData.newPlainText("crypto-scanner", text));
                }
            });
        }

        @JavascriptInterface
        public void share(final String text) {
            MAIN.post(new Runnable() {
                @Override
                public void run() {
                    Activity owner = activity;
                    if (owner == null) {
                        return;
                    }
                    Intent send = new Intent(Intent.ACTION_SEND);
                    send.setType("text/plain");
                    send.putExtra(Intent.EXTRA_TEXT, text);
                    owner.startActivity(Intent.createChooser(send, "اشتراک‌گذاری"));
                }
            });
        }

        @JavascriptInterface
        public void keepScreenOn(final boolean on) {
            MAIN.post(new Runnable() {
                @Override
                public void run() {
                    if (activity != null) {
                        activity.keepOn(on);
                    }
                }
            });
        }

        @JavascriptInterface
        public void askNotifications() {
            MAIN.post(new Runnable() {
                @Override
                public void run() {
                    if (activity != null && Build.VERSION.SDK_INT >= 33
                            && activity.checkSelfPermission(
                            "android.permission.POST_NOTIFICATIONS")
                            != PackageManager.PERMISSION_GRANTED) {
                        activity.requestPermissions(
                                new String[]{"android.permission.POST_NOTIFICATIONS"}, 1);
                    }
                }
            });
        }

        @JavascriptInterface
        public void notifyUser(String title, String text) {
            NotificationManager manager =
                    (NotificationManager) app.getSystemService(Context.NOTIFICATION_SERVICE);
            PendingIntent pending = PendingIntent.getActivity(app, 0,
                    new Intent(app, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
            Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                    ? new Notification.Builder(app, SIGNALS)
                    : new Notification.Builder(app);
            builder.setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentTitle(title)
                    .setContentText(text)
                    .setStyle(new Notification.BigTextStyle().bigText(text))
                    .setContentIntent(pending)
                    .setAutoCancel(true);
            // شناسه جدا تا اعلان «بسته شد» اعلان سیگنال قبلی را پاک نکند
            manager.notify((int) (System.currentTimeMillis() % 100000) + 10, builder.build());
        }
    }
}
