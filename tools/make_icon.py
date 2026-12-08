"""Генерирует icon.ico для сборки (запускается в GitHub Actions)."""
import os, sys
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pygame
import main
from PIL import Image

pygame.init()
pygame.display.set_mode((1, 1))
surf = pygame.Surface((256, 256), pygame.SRCALPHA)
main.make_icon(surf, 256)
img = Image.frombytes("RGBA", (256, 256), pygame.image.tobytes(surf, "RGBA"))
img.save("icon.ico", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("icon.ico готов")
