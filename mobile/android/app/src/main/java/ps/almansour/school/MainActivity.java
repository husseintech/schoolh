package ps.almansour.school;

import android.app.DownloadManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.WebView;
import android.widget.Toast;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;

public class MainActivity extends BridgeActivity {
    static final String SCHOOL_HOST = "schoolhh.vercel.app";

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(EschoolReaderPlugin.class);
        super.onCreate(savedInstanceState);
        getBridge().addWebViewListener(new WebViewListener() {
            @Override
            public void onPageLoaded(WebView webView) {
                addEschoolReader(webView);
            }
        });
        getBridge().getWebView().setDownloadListener((url, userAgent, disposition, mimeType, length) -> {
            Uri uri = Uri.parse(url);
            // The session cookie is only ever attached to downloads from the school site.
            if (!"https".equals(uri.getScheme()) || !SCHOOL_HOST.equals(uri.getHost())) {
                Toast.makeText(this, "تعذر تنزيل هذا الملف من داخل التطبيق", Toast.LENGTH_LONG).show();
                return;
            }
            try {
                String name = URLUtil.guessFileName(url, disposition, mimeType);
                DownloadManager.Request request = new DownloadManager.Request(uri);
                String cookie = CookieManager.getInstance().getCookie(url);
                if (cookie != null) request.addRequestHeader("Cookie", cookie);
                request.addRequestHeader("User-Agent", userAgent);
                request.setMimeType(mimeType);
                request.setTitle(name);
                request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
                getSystemService(DownloadManager.class).enqueue(request);
                Toast.makeText(this, "بدأ تنزيل الملف", Toast.LENGTH_SHORT).show();
            } catch (RuntimeException e) {
                Toast.makeText(this, "تعذر تنزيل الملف", Toast.LENGTH_LONG).show();
            }
        });
    }

    /** في صفحات «مزامنة الإيسكول» فقط: القراءة من التطبيق بدل إضافة Chrome. */
    private void addEschoolReader(WebView webView) {
        if (!EschoolReaderPlugin.onSyncPage(webView.getUrl())) return;
        try {
            String version = new JSONObject(EschoolReaderActivity.asset(this, "manifest.json")).getString("version");
            webView.evaluateJavascript(EschoolReaderActivity.asset(this, "eschool/site_bridge.js").replace("__VERSION__", version), null);
        } catch (IOException | JSONException e) {
            Toast.makeText(this, "ملفات القراءة ناقصة من التطبيق. أعد تثبيته.", Toast.LENGTH_LONG).show();
        }
    }
}
