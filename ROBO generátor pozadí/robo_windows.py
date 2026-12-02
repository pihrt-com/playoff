"""Windows GUI for generating a ROBO background."""
import sys
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageDraw, ImageFilter

def resource(name):
    return Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / name

def generate(year, path):
    if not 2000 <= year <= 2099:
        raise ValueError('Zadejte rok od 2000 do 2099.')
    image = Image.new('RGB', (1920, 1080), 'white')
    draw = ImageDraw.Draw(image)
    points = []
    for i in range(201):
        t = i / 200
        x = 1065 + 860 * t
        y = 954 + 32 * math.sin(t * 2 * math.pi - 0.6)
        points.append((round(x), round(y)))
    draw.line(points, fill='#c25517', width=3, joint='curve')
    logo = Image.open(resource('robo_letters.png')).convert('RGBA')
    alpha = logo.getchannel('A').filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    clean_logo = Image.new('RGBA', logo.size, '#fa8711')
    clean_logo.putalpha(alpha)
    image.paste(clean_logo, (1090, 900), clean_logo)
    for index, digit in enumerate(str(year)):
        mask = digit_mask(digit)
        image.paste('#fa8711', (1515 + index * 98, 900), mask)
    image.save(path, 'PNG')

def digit_mask(digit):
    """Draw custom rounded, wide digits inspired by the original year lettering."""
    scale = 3
    canvas = Image.new('L', (90 * scale, 110 * scale), 0)
    draw = ImageDraw.Draw(canvas)
    def rect(box, fill=255, radius=0):
        box = tuple(v * scale for v in box)
        draw.rounded_rectangle(box, radius=radius * scale, fill=fill)
    if digit == '0':
        rect((0, 0, 89, 109), radius=27)
        rect((19, 19, 70, 90), 0, 12)
    elif digit == '1':
        rect((33, 0, 53, 109)); rect((14, 0, 53, 19)); rect((14, 90, 75, 109))
    elif digit == '2':
        # A continuous S-shaped stroke avoids cutting away the shared centre.
        points = [(0, 10), (60, 10)]
        for i in range(1, 25):
            angle = -math.pi / 2 + math.pi * i / 24
            points.append((60 + 20 * math.cos(angle), 30 + 20 * math.sin(angle)))
        points.append((30, 50))
        for i in range(1, 25):
            angle = -math.pi / 2 - math.pi / 2 * i / 24
            points.append((30 + 20 * math.cos(angle), 70 + 20 * math.sin(angle)))
        points.extend([(10, 100), (89, 100)])
        draw.line([(round(x * scale), round(y * scale)) for x, y in points], fill=255, width=20 * scale, joint='curve')
    elif digit == '3':
        rect((0, 0, 89, 109), radius=25); rect((0, 19, 69, 45), 0); rect((0, 65, 69, 90), 0)
    elif digit == '4':
        rect((0, 0, 19, 65)); rect((70, 0, 89, 109)); rect((0, 48, 89, 67))
    elif digit == '5':
        rect((0, 0, 89, 19)); rect((0, 0, 19, 60)); rect((0, 49, 89, 109), radius=25); rect((0, 68, 69, 90), 0)
    elif digit == '6':
        rect((0, 0, 89, 109), radius=25); rect((20, 19, 89, 45), 0); rect((20, 68, 69, 90), 0)
    elif digit == '7':
        rect((0, 0, 89, 19)); rect((70, 0, 89, 109))
    elif digit == '8':
        rect((0, 0, 89, 109), radius=25); rect((20, 19, 69, 45), 0, 6); rect((20, 65, 69, 90), 0, 6)
    elif digit == '9':
        rect((0, 0, 89, 109), radius=25); rect((20, 19, 69, 42), 0); rect((0, 65, 69, 90), 0)
    return canvas.resize((90, 110), Image.Resampling.LANCZOS)

def main():
    root = tk.Tk()
    root.title('Pozadí ROBO pro Playoff')
    root.geometry('390x155')
    root.resizable(False, False)
    tk.Label(root, text='Rok soutěže:', font=('Arial', 12)).pack(pady=(15, 5))
    year = tk.StringVar(value='2027')
    entry = tk.Entry(root, textvariable=year, justify='center', font=('Arial', 14), width=10)
    entry.pack()
    def save():
        try:
            value = int(year.get())
            if not 2000 <= value <= 2099:
                raise ValueError('Zadejte rok od 2000 do 2099.')
            path = filedialog.asksaveasfilename(title='Uložit pozadí', defaultextension='.png', initialfile=f'ROBO_{value}_Playoff.png', filetypes=[('Obrázek PNG', '*.png')])
            if path:
                generate(value, path)
                messagebox.showinfo('Hotovo', f'Obrázek byl uložen:\n{path}')
        except (ValueError, OSError) as exc:
            messagebox.showerror('Chyba', str(exc))
    tk.Button(root, text='Vytvořit obrázek', command=save, width=20).pack(pady=12)
    entry.focus_set()
    root.mainloop()

if __name__ == '__main__':
    main()
