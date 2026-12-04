"""Generate Android icons, splash screens, notification icon and sound from logo.png."""
import glob, math, os, struct, wave
from PIL import Image, ImageDraw

RES = 'android/app/src/main/res'
BG = (242, 242, 240, 255)
src = Image.open('logo.png').convert('RGBA')
cx, cy, r = 515, 510, 440
big = Image.new('L', (4096, 4096), 0)
ImageDraw.Draw(big).ellipse([(cx - r) * 4, (cy - r) * 4, (cx + r) * 4, (cy + r) * 4], fill=255)
src.putalpha(big.resize(src.size, Image.LANCZOS))
logo = src.crop((cx - r, cy - r, cx + r, cy + r))

def centered(size, scale, bg=(0, 0, 0, 0)):
    w, h = size
    canvas = Image.new('RGBA', size, bg)
    d = int(min(w, h) * scale)
    canvas.alpha_composite(logo.resize((d, d), Image.LANCZOS), ((w - d) // 2, (h - d) // 2))
    return canvas

for density, k in (('mdpi', 1), ('hdpi', 1.5), ('xhdpi', 2), ('xxhdpi', 3), ('xxxhdpi', 4)):
    base, fg = int(48 * k), int(108 * k)
    folder = f'{RES}/mipmap-{density}'
    centered((base, base), 0.94, BG).save(f'{folder}/ic_launcher.png')
    centered((base, base), 1.0).save(f'{folder}/ic_launcher_round.png')
    centered((fg, fg), 0.62).save(f'{folder}/ic_launcher_foreground.png')
    # Status bar icon: white silhouette of an open book under a rising sun.
    s = 384
    icon = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(icon)
    white = (255, 255, 255, 255)
    d.pieslice([122, 86, 262, 226], 180, 360, fill=white)
    for angle in range(200, 341, 35):
        a = math.radians(angle)
        d.line([192 + 92 * math.cos(a), 156 + 92 * math.sin(a), 192 + 132 * math.cos(a), 156 + 132 * math.sin(a)], fill=white, width=20)
    d.polygon([(40, 186), (180, 214), (180, 340), (40, 306)], fill=white)
    d.polygon([(344, 186), (204, 214), (204, 340), (344, 306)], fill=white)
    os.makedirs(f'{RES}/drawable-{density}', exist_ok=True)
    icon.resize((int(24 * k), int(24 * k)), Image.LANCZOS).save(f'{RES}/drawable-{density}/ic_stat_school.png')

for path in glob.glob(f'{RES}/drawable*/splash.png'):
    centered(Image.open(path).size, 0.55, BG).convert('RGB').save(path)

# School chime: three soft rising bell notes.
rate = 44100
samples = [0.0] * int(rate * 1.4)
for freq, start in ((784.0, 0.0), (988.0, 0.2), (1319.0, 0.4)):
    for i in range(int(rate * 0.9)):
        t = i / rate
        env = min(1, t / 0.008) * math.exp(-4.5 * t)
        j = int(start * rate) + i
        samples[j] += 0.33 * env * (math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(4 * math.pi * freq * t))
peak = max(map(abs, samples))
os.makedirs(f'{RES}/raw', exist_ok=True)
with wave.open(f'{RES}/raw/school_chime.wav', 'wb') as out:
    out.setnchannels(1); out.setsampwidth(2); out.setframerate(rate)
    out.writeframes(b''.join(struct.pack('<h', int(v / peak * 28000)) for v in samples))
