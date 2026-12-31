"""Data model, compositing, and XML project IO for Layerist."""

import base64
import io
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from PIL import Image, ImageChops

BLEND_MODES = [
    "normal", "multiply", "screen", "overlay", "darken", "lighten",
    "difference", "exclusion", "add", "soft_light", "hard_light",
    "color_dodge", "color_burn",
]

# ImageChops function name for each blend mode (None = alpha_composite path)
_BLEND_FUNC = {
    "multiply": "multiply",
    "screen": "screen",
    "overlay": "overlay",
    "darken": "darker",
    "lighten": "lighter",
    "difference": "difference",
    "exclusion": "exclusion",
    "add": "add",
    "soft_light": "soft_light",
    "hard_light": "hard_light",
    "color_dodge": "color_dodge",
    "color_burn": "color_burn",
}


def _blend_rgb(top_rgb, bottom_rgb, mode):
    """Blend two RGB images. Returns an RGB image."""
    if mode == "normal":
        return top_rgb
    func_name = _BLEND_FUNC.get(mode)
    func = getattr(ImageChops, func_name, None) if func_name else None
    if func is None:
        return top_rgb
    try:
        return func(top_rgb, bottom_rgb)
    except Exception:
        return top_rgb


@dataclass(eq=False)
class Layer:
    name: str
    kind: str = "image"  # 'image' | 'animation' | 'folder'
    image: Image.Image = None          # PIL RGBA for image layers
    frames: list = field(default_factory=list)  # list[PIL RGBA] for animations
    fps: float = 10.0
    frame_ms: int = 0                   # if >0, frame time in ms overrides fps
    x: int = 0
    y: int = 0
    opacity: int = 100                  # 0-100
    blend: str = "normal"
    visible: bool = True
    locked: bool = False
    channels: dict = field(default_factory=lambda: {"r": True, "g": True, "b": True})
    children: list = field(default_factory=list)  # folders
    expanded: bool = True
    preview: bool = True                # Photoshop-style preview toggle
    frame_idx: int = 0

    # -- helpers ---------------------------------------------------------
    @property
    def is_folder(self):
        return self.kind == "folder"

    @property
    def is_animation(self):
        return self.kind == "animation"

    def current_frame(self):
        if self.is_animation and self.frames:
            return self.frames[self.frame_idx % len(self.frames)]
        return self.image

    def frame_duration(self):
        """Seconds per frame."""
        if self.frame_ms > 0:
            return self.frame_ms / 1000.0
        return 1.0 / max(self.fps, 0.01)

    def effective_image(self, frame_override=None):
        if frame_override is not None and self.is_animation and self.frames:
            return self.frames[frame_override % len(self.frames)]
        return self.current_frame()

    def clone(self, deep_images=False):
        """Shallow-ish copy for undo snapshots. Images are immutable in our
        pipeline (we never mutate them in place), so refs are safe."""
        new = Layer(
            name=self.name, kind=self.kind, x=self.x, y=self.y,
            opacity=self.opacity, blend=self.blend, visible=self.visible,
            locked=self.locked, channels=dict(self.channels),
            expanded=self.expanded, preview=self.preview,
            fps=self.fps, frame_ms=self.frame_ms, frame_idx=self.frame_idx,
        )
        if deep_images:
            new.image = self.image.copy() if self.image else None
            new.frames = [f.copy() for f in self.frames]
        else:
            new.image = self.image
            new.frames = list(self.frames)
        new.children = [c.clone(deep_images) for c in self.children]
        return new


@dataclass
class Document:
    width: int = 800
    height: int = 600
    bg: tuple = (255, 255, 255, 255)   # RGBA
    layers: list = field(default_factory=list)
    path: str = None

    # -- traversal ---------------------------------------------------------
    def iter_layers(self, layers=None):
        """Yield every layer depth-first (folders included)."""
        for layer in (self.layers if layers is None else layers):
            yield layer
            if layer.is_folder:
                yield from self.iter_layers(layer.children)

    def iter_drawables(self, layers=None):
        """Yield non-folder layers in bottom-to-top paint order."""
        for layer in (self.layers if layers is None else layers):
            if layer.is_folder:
                yield from self.iter_drawables(layer.children)
            else:
                yield layer

    def find_layer(self, target, layers=None):
        """Find a layer object by identity anywhere in the tree."""
        for layer in (self.layers if layers is None else layers):
            if layer is target:
                return layer
            if layer.is_folder:
                found = self.find_layer(target, layer.children)
                if found:
                    return found
        return None

    def remove_layer(self, target):
        for coll in (self.layers,):
            if target in coll:
                coll.remove(target)
                return True
        for layer in self.iter_layers():
            if layer.is_folder and target in layer.children:
                layer.children.remove(target)
                return True
        return False

    def snapshot(self):
        """Undo snapshot: copies structure, shares immutable images."""
        return [l.clone(deep_images=False) for l in self.layers]

    def restore(self, snapshot):
        self.layers = [l.clone(deep_images=False) for l in snapshot]


# ---------------------------------------------------------------------------
# Compositing
# ---------------------------------------------------------------------------

def _apply_channels(img, channels):
    if channels.get("r", True) and channels.get("g", True) and channels.get("b", True):
        return img
    r, g, b, a = img.split()
    if not channels.get("r", True):
        r = Image.new("L", img.size, 0)
    if not channels.get("g", True):
        g = Image.new("L", img.size, 0)
    if not channels.get("b", True):
        b = Image.new("L", img.size, 0)
    return Image.merge("RGBA", (r, g, b, a))


def _apply_opacity(img, opacity):
    if opacity >= 100:
        return img
    alpha = img.getchannel("A").point(lambda v: int(v * opacity / 100))
    out = img.copy()
    out.putalpha(alpha)
    return out


def _flatten_layer(layer, frame_override=None):
    img = layer.effective_image(frame_override)
    if img is None:
        return None
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    img = _apply_channels(img, layer.channels)
    img = _apply_opacity(img, layer.opacity)
    return img


def _blend_layer(canvas, tile, x, y, mode):
    """Alpha-aware blend of `tile` (RGBA, layer already positioned) onto
    `canvas` (RGBA) using a separable blend mode.

    out_rgb = a*B(top,bottom) + (1-a)*bottom   per channel
    out_a   = a + bottom_a*(1-a)               ('over' on alpha)
    where a = tile alpha / 255.
    """
    base_rgb = canvas.convert("RGB")
    top_rgb = tile.convert("RGB")
    a = tile.getchannel("A")
    a_rgb = a.convert("RGB")
    inv_rgb = ImageChops.invert(a).convert("RGB")

    blended = _blend_rgb(top_rgb, base_rgb, mode)
    term1 = ImageChops.multiply(blended, a_rgb)
    term2 = ImageChops.multiply(base_rgb, inv_rgb)
    out_rgb = ImageChops.add(term1, term2)

    # alpha: 'over' operator
    a_b = canvas.getchannel("A")
    a_out = ImageChops.add(a, ImageChops.multiply(a_b, ImageChops.invert(a)))

    out = out_rgb.convert("RGBA")
    out.putalpha(a_out)
    return out


def composite(doc, frame_override=None, skip_hidden=True):
    """Render the document to a PIL RGBA image."""
    canvas = Image.new("RGBA", (doc.width, doc.height), doc.bg)
    for layer in doc.iter_drawables():
        if not layer.preview or (skip_hidden and not layer.visible):
            continue
        img = _flatten_layer(layer, frame_override)
        if img is None:
            continue
        tile = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        tile.paste(img, (layer.x, layer.y))
        if layer.blend == "normal":
            canvas = Image.alpha_composite(canvas, tile)
        else:
            canvas = _blend_layer(canvas, tile, layer.x, layer.y, layer.blend)
    return canvas


def fit_to_canvas(img, doc):
    """Scale img down (keeping aspect) if it exceeds the canvas size."""
    if img is None:
        return img
    if img.width <= doc.width and img.height <= doc.height:
        return img
    scale = min(doc.width / img.width, doc.height / img.height)
    nw = max(1, int(round(img.width * scale)))
    nh = max(1, int(round(img.height * scale)))
    return img.resize((nw, nh), Image.LANCZOS)


def transform_image(img, scale_x=100.0, scale_y=100.0, angle=0.0,
                    flip_h=False, flip_v=False):
    """Apply Photoshop-style transform. Returns new image."""
    if img is None:
        return img
    out = img
    sx, sy = scale_x / 100.0, scale_y / 100.0
    if sx != 1.0 or sy != 1.0:
        nw = max(1, int(round(out.width * sx)))
        nh = max(1, int(round(out.height * sy)))
        out = out.resize((nw, nh), Image.LANCZOS)
    if angle:
        out = out.rotate(-angle, expand=True, resample=Image.BICUBIC,
                         fillcolor=(0, 0, 0, 0))
    if flip_h:
        out = out.transpose(Image.FLIP_LEFT_RIGHT)
    if flip_v:
        out = out.transpose(Image.FLIP_TOP_BOTTOM)
    return out


# ---------------------------------------------------------------------------
# XML project IO
# ---------------------------------------------------------------------------

def _img_to_b64(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _b64_to_img(data):
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA")


def layer_to_xml(layer):
    el = ET.Element("layer")
    el.set("name", layer.name)
    el.set("kind", layer.kind)
    el.set("x", str(layer.x))
    el.set("y", str(layer.y))
    el.set("opacity", str(layer.opacity))
    el.set("blend", layer.blend)
    el.set("visible", "1" if layer.visible else "0")
    el.set("locked", "1" if layer.locked else "0")
    el.set("preview", "1" if layer.preview else "0")
    el.set("fps", str(layer.fps))
    el.set("frame_ms", str(layer.frame_ms))
    el.set("expanded", "1" if layer.expanded else "0")
    el.set("frame_idx", str(layer.frame_idx))
    ch = ",".join(k for k, v in layer.channels.items() if v)
    el.set("channels", ch)
    if layer.image is not None:
        el.set("image", _img_to_b64(layer.image))
    if layer.frames:
        for f in layer.frames:
            fe = ET.SubElement(el, "frame")
            fe.text = _img_to_b64(f)
    if layer.is_folder:
        for child in layer.children:
            el.append(layer_to_xml(child))
    return el


def layer_from_xml(el):
    kind = el.get("kind", "image")
    layer = Layer(name=el.get("name", "Layer"), kind=kind)
    layer.x = int(el.get("x", 0))
    layer.y = int(el.get("y", 0))
    layer.opacity = int(el.get("opacity", 100))
    layer.blend = el.get("blend", "normal")
    layer.visible = el.get("visible", "1") == "1"
    layer.locked = el.get("locked", "0") == "1"
    layer.preview = el.get("preview", "1") == "1"
    layer.fps = float(el.get("fps", 10))
    layer.frame_ms = int(el.get("frame_ms", 0))
    layer.expanded = el.get("expanded", "1") == "1"
    layer.frame_idx = int(el.get("frame_idx", 0))
    ch_str = el.get("channels", "r,g,b")
    layer.channels = {"r": "r" in ch_str, "g": "g" in ch_str, "b": "b" in ch_str}
    img_data = el.get("image")
    if img_data:
        layer.image = _b64_to_img(img_data)
    for fe in el.findall("frame"):
        if fe.text:
            layer.frames.append(_b64_to_img(fe.text))
    if kind == "folder":
        for child_el in el:
            if child_el.tag == "layer":
                layer.children.append(layer_from_xml(child_el))
    elif kind == "animation" and not layer.frames and layer.image is not None:
        layer.frames = [layer.image]
        layer.image = None
    return layer


def save_project(doc, path):
    root = ET.Element("project")
    root.set("width", str(doc.width))
    root.set("height", str(doc.height))
    root.set("bg", ",".join(str(c) for c in doc.bg))
    for layer in doc.layers:
        root.append(layer_to_xml(layer))
    tree = ET.ElementTree(root)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def load_project(path):
    tree = ET.parse(path)
    root = tree.getroot()
    doc = Document()
    doc.width = int(root.get("width", 800))
    doc.height = int(root.get("height", 600))
    bg = root.get("bg")
    if bg:
        vals = []
        try:
            vals = [int(c) for c in bg.split(",")]
        except ValueError:
            vals = []
        if len(vals) >= 4:
            doc.bg = tuple(vals[:4])
        elif len(vals) == 3:
            doc.bg = tuple(vals) + (255,)
    doc.layers = [layer_from_xml(el) for el in root if el.tag == "layer"]
    doc.path = path
    return doc
