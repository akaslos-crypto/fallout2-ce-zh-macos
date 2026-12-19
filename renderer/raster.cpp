#include "zhdraw.h"
#include <zlib.h>
extern "C" const unsigned char zhAtlasStart[],zhAtlasEnd[];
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
    struct Page { const Byte* src=nullptr; size_t size=0; std::vector<Byte> glyphs; };
    std::unordered_map<Code,unsigned> index;
    std::array<Page,129> pages;
    unsigned count=0;
    FontCache(){
        const Byte* ptr=zhAtlasStart;
        size_t left=uintptr_t(zhAtlasEnd)-uintptr_t(zhAtlasStart);
        auto take=[&](){uint32_t n=0; if(left>=4){std::memcpy(&n,ptr,4);ptr+=4;left-=4;}return n;};
        count=take();
        if(count==0||count>16000||left<count*4)return;
        index.reserve(count);
        for(unsigned i=0;i<count;++i)index.emplace(take(),i);
        while(left>=8){
            unsigned h=take(), size=take();
            if(size>left||h<1||h>128)return;
            pages[h].src=ptr;pages[h].size=size;
            ptr+=size;left-=size;
        }
    }
    const Byte* mask(Code c,int w,int h){
        auto& page=pages[h];
        const auto hit=index.find(c);
        if(hit==index.end()||!page.src)return nullptr;
        if(page.glyphs.empty()){
            uLongf sz=size_t(count)*h*h;page.glyphs.resize(sz);
            if(uncompress(page.glyphs.data(),&sz,page.src,page.size)!=Z_OK||sz!=page.glyphs.size()){
                page.glyphs.clear();page.src=nullptr;return nullptr;
            }
        }
        return page.glyphs.data()+size_t(hit->second)*h*h;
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

static void drawLine(bool ink,Byte* dest,int pitch,int width,int h,const char* utf8,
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
                const auto mask = fonts.mask(c,w,h);
                if(!mask){x+=w;continue;}
                const int cols = std::min(w,width - x - offset);
                for (int y=0;y<h-offset;++y) {
                    Byte* dst = dest + std::size_t(y+offset)*pitch + x + offset;
                    for (int j=0;j<cols;++j) {
                        const int a = mask[y*w+j];
                        if (a < 8) continue;
                        // Dark strokes on paper need a tighter edge than a glowing CRT font.
                        const int coverage = ink ? std::clamp((a * 3) / 2 - 46, 0, 255)
                            : offset ? std::min(255,a*5/4)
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

extern "C" void zhDraw(Byte* dest,int pitch,int width,int h,const char* utf8,
    int paletteIndex,int shadow,const Byte* paletteRGB6) {
    drawLine(false,dest,pitch,width,h,utf8,paletteIndex,shadow,paletteRGB6);
}
extern "C" void zhDrawInk(Byte* dest,int pitch,int width,int h,const char* utf8,
    int paletteIndex,const Byte* paletteRGB6) {
    drawLine(true,dest,pitch,width,h,utf8,paletteIndex,0,paletteRGB6);
}
