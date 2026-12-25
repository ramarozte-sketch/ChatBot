package pt.teste.vazio;
public class M extends android.app.Activity { public void onCreate(android.os.Bundle b){ super.onCreate(b); android.webkit.WebView w=new android.webkit.WebView(this); w.getSettings().setJavaScriptEnabled(true); setContentView(w); w.loadUrl("file:///android_asset/index.html"); } }
