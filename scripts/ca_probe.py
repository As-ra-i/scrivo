"""Offline CoreAnimation renderer (CARenderer + Metal) to look at CAFilter output
without a screen. Used to calibrate the private `displacementMap` filter.

Dev-only dependency (not part of the app): uv pip install --python .venv/bin/python pyobjc-framework-Metal
"""
import os
import sys
import time

import numpy as np
import objc
import Metal
import Quartz
from Quartz import (CALayer, CATransaction, CARenderer, CGRectMake, CGColorSpaceCreateDeviceRGB,
                    CGImageGetWidth, CACurrentMediaTime)
from AppKit import NSBitmapImageRep

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

CAFilter = objc.lookUpClass("CAFilter")


def cgimage_from_rgba(arr):
    """uint8 HxWx4 (row 0 = top) -> CGImage."""
    h, w = arr.shape[:2]
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, w, h, 8, 4, True, False, "NSDeviceRGBColorSpace", w * 4, 32)
    rep.bitmapData()[:h * w * 4] = np.ascontiguousarray(arr).tobytes()
    return rep.CGImage()


class Renderer:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.dev = Metal.MTLCreateSystemDefaultDevice()
        desc = Metal.MTLTextureDescriptor.texture2DDescriptorWithPixelFormat_width_height_mipmapped_(
            Metal.MTLPixelFormatBGRA8Unorm, w, h, False)
        desc.setUsage_(Metal.MTLTextureUsageRenderTarget | Metal.MTLTextureUsageShaderRead)
        desc.setStorageMode_(Metal.MTLStorageModeShared)
        self.tex = self.dev.newTextureWithDescriptor_(desc)
        self.renderer = CARenderer.rendererWithMTLTexture_options_(self.tex, None)
        self.renderer.setBounds_(CGRectMake(0, 0, w, h))

    def render(self, root):
        """Render `root` (a CALayer sized w x h, origin bottom-left) -> float RGB HxWx3, row 0 = top."""
        self.renderer.setLayer_(root)
        CATransaction.flush()
        self.renderer.beginFrameAtTime_timeStamp_(CACurrentMediaTime(), None)
        self.renderer.addUpdateRect_(CGRectMake(0, 0, self.w, self.h))
        self.renderer.render()
        self.renderer.endFrame()
        # Rendering is asynchronous; give the GPU a moment and fence on a fresh queue.
        time.sleep(0.15)
        cb = self.dev.newCommandQueue().commandBuffer(); cb.commit(); cb.waitUntilCompleted()
        buf = bytearray(self.w * self.h * 4)
        region = Metal.MTLRegion(Metal.MTLOrigin(0, 0, 0), Metal.MTLSize(self.w, self.h, 1))
        self.tex.getBytes_bytesPerRow_fromRegion_mipmapLevel_(buf, self.w * 4, region, 0)
        bgra = np.frombuffer(bytes(buf), dtype=np.uint8).reshape(self.h, self.w, 4)
        rgb = bgra[..., [2, 1, 0]].astype(float) / 255.0
        return rgb[::-1]  # texture row 0 is the bottom (CA origin), flip to row 0 = top


def image_layer(arr, w, h):
    layer = CALayer.layer()
    layer.setFrame_(CGRectMake(0, 0, w, h))
    layer.setContents_(cgimage_from_rgba(arr))
    layer.setContentsScale_(1.0)
    return layer
