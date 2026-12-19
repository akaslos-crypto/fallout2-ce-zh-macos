#include "paint.cpp"
#include <fstream>
#include <set>
#include <zlib.h>
int main(){
    std::ifstream pack("baked/zh/local.pak", std::ios::binary);
    uint32_t headers[3]={}; pack.read((char*)headers,12);
    std::set<Code> codes;
    for(Code c=32;c<127;c++)codes.insert(c);
    for(unsigned i=0; i<headers[1];++i){
        Byte b[5]={};pack.read((char*)b,4);
        const Byte* p=b;
        codes.insert(nextCode(p));
    }
    if(!pack || codes.size()<2000)return 1;
    std::ofstream out("baked/atlas.bin",std::ios::binary);
    auto put=[&](uint32_t n){out.write((const char*)&n,4);};
    put(codes.size());
    for(auto c:codes)put(c);
    FontCache fonts;
    for(int h:{10,11,12,13,14,15,16,17,23,25}){
        std::vector<Byte> plain;
        for(Code c:codes){
            int w=advance(c,h);
            auto pixels=w>0?fonts.render(c,w,h):std::vector<Byte>();
            pixels.resize(h*h);
            plain.insert(plain.end(),pixels.begin(),pixels.end());
        }
        uLongf cap=compressBound(plain.size());
        std::vector<Byte> buf(cap);
        if(compress2(buf.data(), &cap,plain.data(),plain.size(),6)!=Z_OK)return 2;
        put(h);put(cap);out.write((char*)buf.data(),cap);
        fprintf(stderr,"font %d: %u glyphs, %lu bytes\n",h,unsigned(codes.size()),cap);
    }
    out.close();
    return out ? 0 : 3;
}
