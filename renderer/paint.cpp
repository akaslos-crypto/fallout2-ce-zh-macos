#include "zhdraw.h"
#include <CoreFoundation/CoreFoundation.h>
#include <CoreGraphics/CoreGraphics.h>
#include <CoreText/CoreText.h>
#include <algorithm>
#include <array>
#include <cassert>
#include <climits>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <unordered_map>
#include <vector>

namespace {
using Byte = unsigned char;
using Code = std::uint32_t;
constexpr int kMaxHeight = 128;
constexpr int kLevels = 16;

Code nextCode(const Byte*& p) {
    const Byte a = *p++;
    if (a < 0x80) return a;
    if (a < 0xC2 || a > 0xF4) return 0xFFFD;
    const int more = a < 0xE0 ? 1 : a < 0xF0 ? 2 : 3;
    Code n = a & (0x7Fu >> (more + 1));
    for (int i = 0; i < more; ++i) {
        if ((*p & 0xC0) != 0x80) return 0xFFFD;
        n = (n << 6) | (*p++ & 0x3F);
    }
    if (n > 0x10ffff || (n >= 0xd800 && n <= 0xdfff)
        || (more == 2 && n < 0x800) || (more == 3 && n < 0x10000))
        return 0xFFFD;
    return n;
}
int advance(Code c, int h) {
    if (c == '\t') return 2 * h;
    if (c < ' ' || c == 0x7F || (c >= 0x300 && c <= 0x36F)
        || (c >= 0x200B && c <= 0x200F) || (c >= 0xFE00 && c <= 0xFE0F)
        || c == 0xFEFF) return 0;
    return (c <= 0x024F || (c >= 0xFF61 && c <= 0xFF9F)) ? (h + 1) / 2 : h;
}
bool isBlank(Code c) { return c == ' ' || c == '\t' || c == 0xA0 || c == 0x3000; }

struct FontCache {
    CTFontRef regular, medium, fallback;
    CGColorSpaceRef gray;
    std::unordered_map<Code,std::vector<Byte>> cache;
    std::size_t bytes = 0;
    FontCache() : regular(CTFontCreateWithName(CFSTR("PingFangSC-Regular"), 1000, nullptr)),
        medium(CTFontCreateWithName(CFSTR("PingFangSC-Medium"), 1000, nullptr)),
        fallback(CTFontCreateWithName(CFSTR("STHeitiSC-Medium"), 1000, nullptr)),
        gray(CGColorSpaceCreateDeviceGray()) {}
    FontCache(const FontCache&) = delete;
    ~FontCache() {
        if (regular) CFRelease(regular);
        if (medium) CFRelease(medium);
        if (fallback) CFRelease(fallback);
        if (gray) CGColorSpaceRelease(gray);
    }

    std::vector<Byte> render(Code c, int w, int h) const {
        std::vector<Byte> pixels(w*h,0);
        UniChar chars[2] = {};
        if (c < 0x10000) chars[0] = UniChar(c);
        else {
            chars[0] = UniChar(0xd800 + ((c - 0x10000) >> 10));
            chars[1] = UniChar(0xdc00 + ((c - 0x10000) & 0x3ff));
        }
        const CFIndex count = chars[1] ? 2 : 1;
        CTFontRef font = h < 14 ? medium : regular;
        CGGlyph glyphs[2] = {};
        if (!font || !CTFontGetGlyphsForCharacters(font, chars, glyphs, count) || !glyphs[0]) {
            font = fallback;
            if (!font) return pixels;
            if (!CTFontGetGlyphsForCharacters(font, chars, glyphs, count) || !glyphs[0]) {
                UniChar box = 0x25a1;
                CTFontGetGlyphsForCharacters(font, &box, glyphs, 1);
            }
        }
        auto path = CTFontCreatePathForGlyph(font, glyphs[0], nullptr);
        if (!path) return pixels;
        CGContextRef ctx = gray ? CGBitmapContextCreate(pixels.data(),w,h,8,w,gray,
            kCGImageAlphaNone) : nullptr;
        if (ctx) {
            const CGRect ink = CGPathGetPathBoundingBox(path);
            const double em = h / 1000.0;
            const bool full = w == h;
            const double sx = std::min(em,std::max(0.5,w-(full?0.85:0.65))/std::max(1.0,ink.size.width));
            const double sy = std::min(em,std::max(0.5,h-0.55)/std::max(1.0,ink.size.height));
            const double dx = (w - ink.size.width*sx) * 0.5 - ink.origin.x*sx;
            const double base = (full?0.145:0.18)*h;
            const double dy = std::max(-ink.origin.y*sy,
                std::min(base, h - CGRectGetMaxY(ink)*sy));
            CGContextSetShouldAntialias(ctx,true);
            CGContextSetGrayFillColor(ctx,1,1);
            CGContextTranslateCTM(ctx,dx,dy);
            CGContextScaleCTM(ctx,sx,sy);
            CGContextAddPath(ctx,path);
            CGContextFillPath(ctx);
            CGContextRelease(ctx);
        }
        CGPathRelease(path);
        return pixels;
    }

    const std::vector<Byte>& mask(Code c, int w, int h) {
        const Code key = (Code(h) << 21) | c;
        auto m = cache.find(key);
        if (m != cache.end()) return m->second;
        if (cache.size() >= 16000 || bytes >= 8*1024*1024) {
            cache.clear();
            bytes = 0;
        }
        bytes += w * h;
        return cache.emplace(key,render(c,w,h)).first->second;
    }
};

// Stay out of the transparent and animated palette ranges when mixing edges.
// The original foreground and background are always candidates, including
// the special indices that some game surfaces request explicitly.
struct Palette {
    std::array<Byte,768> rgb{};
    struct Row { Byte color[kLevels]; };
    std::unordered_map<int,Row> mix;
    int black = 0;
    bool valid = false;
    int nearest(int r, int g, int b, int fg = -1, int bg = -1) const {
        int score = INT_MAX, best = 1;
        auto candidate = [&](int i) {
            int dr = int(rgb[i*3])-r, dg = int(rgb[i*3+1])-g, db = int(rgb[i*3+2])-b;
            int d = 2*dr*dr + 3*dg*dg + db*db;
            if (d < score) { score = d; best = i; }
        };
        if (fg >= 0) candidate(fg);
        if (bg > 0) candidate(bg);
        for (int i=1; i<229 && score; ++i) {
            if (rgb[i*3] <= 63 && rgb[i*3+1] <= 63 && rgb[i*3+2] <= 63)
                candidate(i);
        }
        return best;
    }
    void sync(const Byte* pal) {
        if (valid && std::memcmp(rgb.data(),pal,rgb.size()) == 0) return;
        std::memcpy(rgb.data(),pal,rgb.size());
        valid = true;
        mix.clear();
        black = nearest(0,0,0);
    }
    Byte blend(Byte bg, Byte fg, int alpha) {
        if (bg == fg || alpha < 9) return bg;
        if (alpha >= 247) return fg;
        const int key = (int(fg) << 8) + bg;
        auto m = mix.find(key);
        if (m == mix.end()) {
            Row row;
            row.color[0] = bg;
            row.color[15] = fg;
            auto channel = [&](int i,int k) {
                return (rgb[3*int(fg)+i]*k + rgb[3*int(bg)+i]*(15-k) + 7)/15;
            };
            for (int k=1;k<15;++k)
                row.color[k] = Byte(nearest(channel(0,k),channel(1,k),channel(2,k),fg,bg));
            m = mix.emplace(key,row).first;
        }
        return m->second.color[(alpha+8)/17];
    }
};
} // namespace

extern "C" int zhWidth(const char* utf8,int h) {
    if (!utf8 || h <= 0 || h > kMaxHeight) return 0;
    const Byte* p = reinterpret_cast<const Byte*>(utf8);
    int result = 0;
    while (*p && *p != '\n' && *p != '\r') {
        const int n = advance(nextCode(p),h);
        if (result > INT_MAX - n) return INT_MAX;
        result += n;
    }
    return result;
}

extern "C" void zhDraw(Byte* dest,int pitch,int width,int h,const char* utf8,
    int paletteIndex,int shadow,const Byte* paletteRGB6) {
    if (!dest || !utf8 || !*utf8 || pitch <= 0 || width <= 0 || h <= 0 || h>kMaxHeight) return;
    width = std::min(width,pitch);
    static thread_local FontCache fonts;
    static thread_local Palette palette;
    if (paletteRGB6) palette.sync(paletteRGB6);
    const Byte color = Byte(paletteIndex & 0xff);
    const Byte dark = paletteRGB6 ? Byte(palette.black) : 0;
    for (int offset = shadow?1:0;offset>=0;--offset) {
        const Byte* p = reinterpret_cast<const Byte*>(utf8);
        int x = 0;
        while (*p && *p != '\n' && *p != '\r') {
            const Code c = nextCode(p);
            const int w = advance(c,h);
            if (w > width - x) break;
            if (w && !isBlank(c)) {
                const auto& mask = fonts.mask(c,w,h);
                const int cols = std::min(w,width - x - offset);
                for (int y=0;y<h-offset;++y) {
                    Byte* dst = dest + std::size_t(y+offset)*pitch + x + offset;
                    for (int j=0;j<cols;++j) {
                        const int a = mask[y*w+j];
                        if (a < 8) continue;
                        const int coverage = offset ? std::min(255,a*5/4)
                            : std::min(255,a + ((a*(255-a))>>8));
                        if (paletteRGB6) dst[j] = palette.blend(dst[j],offset?dark:color,coverage);
                        else if (a >= (h <= 12 ? 77 : 91)) dst[j] = offset?dark:color;
                    }
                }
            }
            x += w;
        }
    }
}
