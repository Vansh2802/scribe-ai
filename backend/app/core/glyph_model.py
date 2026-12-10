"""
AI glyph model: a Conditional Variational Autoencoder (CVAE) trained on YOUR letters.

Why: the template gives only 3 samples of each character. Real handwriting
never repeats a letter exactly, so with 3 variants long texts start to look
repetitive. The CVAE learns a smooth "space" of how you write each character
and can then draw unlimited NEW variants that still look like yours.

How it works (explainable in one breath):
  * Encoder: glyph image (64x64) + which character it is  ->  mean & variance
    of a 16-number latent code z (the "style" of this particular instance).
  * Decoder: z + which character  ->  glyph image.
  * Training loss = reconstruction error (draw back the same glyph)
                  + small KL term (keep z's distribution smooth, so nearby z
                    values decode to plausible letters).
  * Generation: take the latent code of one of your real samples, add a little
    random noise, decode -> a new, slightly different version of your letter.

Data augmentation (small random rotation/scale/shift each step) makes 3
samples per character enough to train without just memorising them.

Glyph framing: every glyph is pasted into a fixed square "frame" with the
baseline at a fixed row (taken from the template box geometry), so the model
also learns where letters sit relative to the line (descenders hang below).
"""
from __future__ import annotations

import logging
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from app import config
from app.core.charset import mm_to_px
from app.core.style_store import Glyph, StyleProfile

log = logging.getLogger(__name__)
S = config.GLYPH_MODEL_SIZE


def torch_available() -> bool:
    """The AI feature is optional: the app still works without PyTorch."""
    try:
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# Framing: glyph <-> fixed-size square image
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Frame:
    """Fixed square frame in scan pixels (300 DPI) with a known baseline row."""
    side: int
    baseline: int


def default_frame() -> Frame:
    """Frame = the inside of a template box, so every glyph fits."""
    m = config.BOX_INNER_MARGIN_MM
    side = round(mm_to_px(config.BOX_H_MM - 2 * m, config.SCAN_DPI))
    baseline = round(mm_to_px(config.BOX_H_MM * config.BASELINE_RATIO - m, config.SCAN_DPI))
    return Frame(side, baseline)


def glyph_to_array(g: Glyph, frame: Frame) -> np.ndarray:
    """Paste a glyph's alpha into the frame (centred, baseline aligned), resize to SxS."""
    canvas = Image.new("L", (frame.side, frame.side), 0)
    alpha = g.image.getchannel("A")
    x = (frame.side - alpha.width) // 2
    y = frame.baseline - g.baseline_offset
    canvas.paste(alpha, (x, y))
    return np.asarray(canvas.resize((S, S), Image.BILINEAR), np.float32) / 255.0


def array_to_glyph(a: np.ndarray, char: str, ink: tuple[int, int, int], frame: Frame) -> Glyph | None:
    """Turn a model output (SxS, 0..1) back into a trimmed RGBA glyph."""
    # VAE outputs are a bit soft: stretch contrast so strokes look like ink.
    a = np.clip((a - config.GLYPH_ALPHA_LOW) / (config.GLYPH_ALPHA_HIGH - config.GLYPH_ALPHA_LOW), 0, 1)
    big = Image.fromarray((a * 255).astype(np.uint8), "L").resize((frame.side, frame.side), Image.BICUBIC)
    arr = np.asarray(big)
    ys, xs = np.nonzero(arr > 40)
    if len(ys) < 10:
        return None
    p = config.GLYPH_PAD_PX
    y0, y1 = max(ys.min() - p, 0), min(ys.max() + p + 1, frame.side)
    x0, x1 = max(xs.min() - p, 0), min(xs.max() + p + 1, frame.side)
    crop = arr[y0:y1, x0:x1]
    rgba = np.zeros((*crop.shape, 4), np.uint8)
    rgba[..., :3] = ink
    rgba[..., 3] = crop
    return Glyph(char, -1, Image.fromarray(rgba, "RGBA"), frame.baseline - y0)


# ---------------------------------------------------------------------------
# The network
# ---------------------------------------------------------------------------
def build_model(n_chars: int):
    """Create the CVAE (defined inside a function so torch is only imported when used)."""
    import torch
    from torch import nn

    L, E = config.GLYPH_LATENT_DIM, config.GLYPH_EMBED_DIM

    class GlyphCVAE(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.embed = nn.Embedding(n_chars, E)       # "which character" as a learned vector
            self.enc = nn.Sequential(                    # 1x64x64 -> 128x4x4
                nn.Conv2d(1, 32, 4, 2, 1), nn.LeakyReLU(0.2),
                nn.Conv2d(32, 64, 4, 2, 1), nn.BatchNorm2d(64), nn.LeakyReLU(0.2),
                nn.Conv2d(64, 128, 4, 2, 1), nn.BatchNorm2d(128), nn.LeakyReLU(0.2),
                nn.Conv2d(128, 128, 4, 2, 1), nn.LeakyReLU(0.2),
                nn.Flatten(),
            )
            self.to_mu = nn.Linear(128 * 16 + E, L)
            self.to_logvar = nn.Linear(128 * 16 + E, L)
            self.dec_in = nn.Linear(L + E, 128 * 16)
            self.dec = nn.Sequential(                    # 128x4x4 -> 1x64x64
                nn.ConvTranspose2d(128, 128, 4, 2, 1), nn.BatchNorm2d(128), nn.ReLU(),
                nn.ConvTranspose2d(128, 64, 4, 2, 1), nn.BatchNorm2d(64), nn.ReLU(),
                nn.ConvTranspose2d(64, 32, 4, 2, 1), nn.BatchNorm2d(32), nn.ReLU(),
                nn.ConvTranspose2d(32, 1, 4, 2, 1), nn.Sigmoid(),
            )

        def encode(self, x, c):
            h = torch.cat([self.enc(x), self.embed(c)], dim=1)
            return self.to_mu(h), self.to_logvar(h)

        def decode(self, z, c):
            h = self.dec_in(torch.cat([z, self.embed(c)], dim=1)).view(-1, 128, 4, 4)
            return self.dec(h)

        def forward(self, x, c):
            mu, logvar = self.encode(x, c)
            z = mu + torch.randn_like(mu) * torch.exp(0.5 * logvar)  # reparameterisation trick
            return self.decode(z, c), mu, logvar

    return GlyphCVAE()


def _augment(x, rng: "random.Random"):
    """Random small rotation / scale / shift of a batch (torch affine grid)."""
    import torch
    import torch.nn.functional as F

    n = x.shape[0]
    mats = []
    for _ in range(n):
        a = math.radians(rng.uniform(-1, 1) * config.GLYPH_AUG_ROTATE_DEG)
        s = 1 + rng.uniform(-1, 1) * config.GLYPH_AUG_SCALE
        t = config.GLYPH_AUG_SHIFT_PX * 2 / S
        mats.append([[math.cos(a) / s, -math.sin(a) / s, rng.uniform(-t, t)],
                     [math.sin(a) / s, math.cos(a) / s, rng.uniform(-t, t)]])
    grid = F.affine_grid(torch.tensor(mats, dtype=torch.float32), list(x.shape), align_corners=False)
    return F.grid_sample(x, grid, align_corners=False)


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------
def train(style: StyleProfile, out_path: Path, epochs: int = config.GLYPH_TRAIN_EPOCHS,
          seed: int = 0, progress=None) -> dict:
    """Train the CVAE on a style's glyphs and save it to `out_path`.

    `progress(epoch, total, loss)` is called every few epochs if given.
    Returns a small summary dict (for meta.json / the UI).
    """
    import torch
    import torch.nn.functional as F

    if not style.glyphs:
        raise ValueError("This style has no letters yet. Upload the filled-in template first.")
    torch.manual_seed(seed)
    rng = random.Random(seed)
    frame = default_frame()
    chars = sorted({g.char for g in style.glyphs})
    idx = {c: i for i, c in enumerate(chars)}
    x = torch.tensor(np.stack([glyph_to_array(g, frame) for g in style.glyphs]))[:, None]
    c = torch.tensor([idx[g.char] for g in style.glyphs])

    model = build_model(len(chars))
    opt = torch.optim.Adam(model.parameters(), lr=config.GLYPH_LEARNING_RATE)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    t0, loss_val = time.time(), 0.0
    model.train()
    for epoch in range(epochs):
        perm = torch.randperm(len(x))
        for i in range(0, len(x), config.GLYPH_BATCH_SIZE):
            b = perm[i:i + config.GLYPH_BATCH_SIZE]
            xb = _augment(x[b], rng)
            recon, mu, logvar = model(xb, c[b])
            rec = F.binary_cross_entropy(recon, xb, reduction="sum") / len(b)
            kl = -0.5 * torch.sum(1 + logvar - mu.pow(2) - logvar.exp()) / len(b)
            loss = rec + config.GLYPH_KL_WEIGHT * S * S * kl / config.GLYPH_LATENT_DIM
            opt.zero_grad()
            loss.backward()
            opt.step()
            loss_val = float(loss.detach())
        sched.step()
        if progress and (epoch % 10 == 0 or epoch == epochs - 1):
            progress(epoch + 1, epochs, loss_val)

    # Remember the latent code of every real sample: generation starts from these.
    model.eval()
    with torch.no_grad():
        mu, _ = model.encode(x, c)
    torch.save({"state": model.state_dict(), "chars": chars, "char_of_sample": [g.char for g in style.glyphs],
                "mu": mu, "frame": (frame.side, frame.baseline)}, out_path)
    info = {"epochs": epochs, "final_loss": round(loss_val, 2), "train_seconds": round(time.time() - t0, 1),
            "chars": len(chars), "samples": len(style.glyphs)}
    log.info("Glyph model trained: %s", info)
    return info


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------
class GlyphGenerator:
    """Loads a trained model and produces new glyph variants on demand."""

    def __init__(self, path: Path, ink: tuple[int, int, int]) -> None:
        import torch

        ckpt = torch.load(path, map_location="cpu", weights_only=True)
        self.torch = torch
        self.chars: list[str] = ckpt["chars"]
        self.idx = {ch: i for i, ch in enumerate(self.chars)}
        self.model = build_model(len(self.chars))
        self.model.load_state_dict(ckpt["state"])
        self.model.eval()
        self.frame = Frame(*ckpt["frame"])
        self.ink = ink
        self.mu_by_char: dict[str, list] = {}
        for ch, m in zip(ckpt["char_of_sample"], ckpt["mu"]):
            self.mu_by_char.setdefault(ch, []).append(m)

    def has(self, ch: str) -> bool:
        return ch in self.idx

    def sample(self, ch: str, rng: random.Random,
               temperature: float = config.GLYPH_SAMPLE_TEMPERATURE) -> Glyph | None:
        """A new variant of `ch`: a real sample's latent code + noise, decoded."""
        if ch not in self.idx:
            return None
        torch = self.torch
        base = rng.choice(self.mu_by_char[ch])
        noise = torch.tensor([rng.gauss(0, 1) for _ in range(len(base))]) * temperature
        z = (base + noise * config.GLYPH_NOISE_SCALE)[None]
        with torch.no_grad():
            out = self.model.decode(z, torch.tensor([self.idx[ch]]))[0, 0].numpy()
        return array_to_glyph(out, ch, self.ink, self.frame)
