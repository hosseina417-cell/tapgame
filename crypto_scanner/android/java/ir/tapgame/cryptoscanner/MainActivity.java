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
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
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
 * پوسته اندروید: رابط در assets/index.html اجرا می‌شود.
 * درخواست‌های شبکه از جاوا انجام می‌شود (بدون محدودیت CORS) و فقط به دامنه‌های مجاز.
 * هیچ سفارش خرید یا فروشی ارسال نمی‌شود.
 */
public class MainActivity extends Activity {
    private static final String CHANNEL = "signals";
    private static final int MAX_BODY = 8 * 1024 * 1024;
    private static final Set<String> HOSTS = new HashSet<String>(Arrays.asList(
            "data-api.binance.vision", "api.binance.com", "api.exchange.coinbase.com",
            "api.kraken.com", "api.coingecko.com", "api.telegram.org"));

    private final ExecutorService pool = Executors.newFixedThreadPool(4);
    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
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
        web.addJavascriptInterface(new Bridge(), "Native");
        setContentView(web);
        createChannel();
        web.loadUrl("file:///android_asset/index.html");
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("window.onBack && window.onBack()", new ValueCallback<String>() {
            @Override
            public void onReceiveValue(String handled) {
                if (!"true".equals(handled)) {
                    moveTaskToBack(true);
                }
            }
        });
    }

    @Override
    protected void onDestroy() {
        pool.shutdownNow();
        web.destroy();
        super.onDestroy();
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager manager =
                    (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            manager.createNotificationChannel(new NotificationChannel(
                    CHANNEL, "سیگنال‌ها", NotificationManager.IMPORTANCE_DEFAULT));
        }
    }

    private void reply(final String id, final int status, final String body,
                       final String retryAfter) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                web.evaluateJavascript("window.onHttp(" + JSONObject.quote(id) + "," + status
                        + "," + JSONObject.quote(body) + "," + JSONObject.quote(retryAfter) + ")",
                        null);
            }
        });
    }

    private void fetch(String id, String address, String apiKey) {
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
            connection.setRequestProperty("User-Agent", "crypto-scanner/1.0");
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

    /** متدهای قابل فراخوانی از JavaScript. */
    private class Bridge {
        @JavascriptInterface
        public void httpGet(final String id, final String url, final String apiKey) {
            pool.execute(new Runnable() {
                @Override
                public void run() {
                    fetch(id, url, apiKey);
                }
            });
        }

        @JavascriptInterface
        public void copy(final String text) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    ClipboardManager clipboard =
                            (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                    clipboard.setPrimaryClip(ClipData.newPlainText("crypto-scanner", text));
                }
            });
        }

        @JavascriptInterface
        public void share(String text) {
            Intent send = new Intent(Intent.ACTION_SEND);
            send.setType("text/plain");
            send.putExtra(Intent.EXTRA_TEXT, text);
            startActivity(Intent.createChooser(send, "اشتراک‌گذاری"));
        }

        @JavascriptInterface
        public void keepScreenOn(final boolean on) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (on) {
                        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    } else {
                        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    }
                }
            });
        }

        @JavascriptInterface
        public void askNotifications() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(
                            "android.permission.POST_NOTIFICATIONS")
                            != PackageManager.PERMISSION_GRANTED) {
                        requestPermissions(
                                new String[]{"android.permission.POST_NOTIFICATIONS"}, 1);
                    }
                }
            });
        }

        @JavascriptInterface
        public void notifyUser(String title, String text) {
            NotificationManager manager =
                    (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            Intent open = new Intent(MainActivity.this, MainActivity.class);
            PendingIntent pending = PendingIntent.getActivity(MainActivity.this, 0, open,
                    PendingIntent.FLAG_IMMUTABLE);
            Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                    ? new Notification.Builder(MainActivity.this, CHANNEL)
                    : new Notification.Builder(MainActivity.this);
            builder.setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentTitle(title)
                    .setContentText(text)
                    .setStyle(new Notification.BigTextStyle().bigText(text))
                    .setContentIntent(pending)
                    .setAutoCancel(true);
            manager.notify(1, builder.build());
        }
    }
}
