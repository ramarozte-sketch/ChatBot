# Instala o Wan 2.2 TI2V-5B (video) no ComfyUI deste portatil. Grande: ~18 GB de download.
# Corre uma vez. Depois usa o Gerar-Video.ps1.
$ErrorActionPreference = 'Stop'
$comfy = Join-Path $HOME 'ComfyUI'
if (-not (Test-Path (Join-Path $comfy 'main.py'))) { Write-Host 'Nao encontrei o ComfyUI em' $comfy '- corre primeiro o instalador da IA Local.'; Read-Host 'Enter para sair'; exit 1 }

$ficheiros = @(
  @{ url = 'https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors'; pasta = 'models\diffusion_models'; nome = 'wan2.2_ti2v_5B_fp16.safetensors' },
  @{ url = 'https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors'; pasta = 'models\text_encoders'; nome = 'umt5_xxl_fp8_e4m3fn_scaled.safetensors' },
  @{ url = 'https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors'; pasta = 'models\vae'; nome = 'wan2.2_vae.safetensors' }
)

foreach ($f in $ficheiros) {
  $dir = Join-Path $comfy $f.pasta
  New-Item -ItemType Directory -Force $dir | Out-Null
  $dest = Join-Path $dir $f.nome
  if (Test-Path $dest) { Write-Host "Ja existe: $($f.nome)"; continue }
  Write-Host "A descarregar $($f.nome) (pode demorar muito tempo)..."
  Start-BitsTransfer -Source $f.url -Destination $dest -DisplayName $f.nome -Description 'Wan 2.2 TI2V-5B'
  Write-Host "Pronto: $($f.nome)"
}

# Fluxo de trabalho (formato API do ComfyUI), usado pelo Gerar-Video.ps1
$wf = @'
{
  "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
  "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
  "3": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
  "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "PROMPT", "clip": ["2", 0]}},
  "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry, low quality, distorted, watermark, text", "clip": ["2", 0]}},
  "6": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 8}},
  "7": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["3", 0], "width": 640, "height": 352, "length": 81, "batch_size": 1}},
  "8": {"class_type": "KSampler", "inputs": {"model": ["6", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["7", 0], "seed": 1, "steps": 20, "cfg": 5.0, "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1.0}},
  "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
  "10": {"class_type": "SaveAnimatedWEBP", "inputs": {"images": ["9", 0], "filename_prefix": "Wan22", "fps": 24, "lossless": false, "quality": 85, "method": "default"}}
}
'@
$pastaWf = Join-Path $comfy 'workflows-ia'
New-Item -ItemType Directory -Force $pastaWf | Out-Null
[IO.File]::WriteAllText((Join-Path $pastaWf 'wan22-ti2v-5b.json'), $wf, (New-Object Text.UTF8Encoding $false))
Write-Host ''
Write-Host 'Video instalado. Para gerar um video:  powershell -File Gerar-Video.ps1 "descricao do video"'
Read-Host 'Enter para sair'
