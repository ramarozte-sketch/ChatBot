package pt.rui.chatlocal.ui

import android.content.Context
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning

/** Abre o leitor de codigos QR do Google (nao precisa de permissao da camara). */
fun scanQr(ctx: Context, onResult: (String) -> Unit, onError: (String) -> Unit) {
    val options = GmsBarcodeScannerOptions.Builder()
        .setBarcodeFormats(Barcode.FORMAT_QR_CODE)
        .build()
    GmsBarcodeScanning.getClient(ctx, options)
        .startScan()
        .addOnSuccessListener { code -> code.rawValue?.let(onResult) ?: onError("Código vazio") }
        .addOnCanceledListener { }
        .addOnFailureListener { e -> onError(e.message ?: "Não foi possível abrir o leitor de QR") }
}
