#ifndef FO2_ZHDRAW_H
#define FO2_ZHDRAW_H

#ifdef __cplusplus
extern "C" {
#endif
/* One NUL-terminated UTF-8 line. Han characters occupy height pixels, ASCII
   occupies ceil(height/2). Newline and CR terminate the line. Valid heights
   are 1..128. Width excludes any extra padding or margins. */
int zhWidth(const char* utf8, int height);

/* dest points to top left of the writable region. pitch is positive in bytes.
   maxWidth is the number of remaining safe pixels on a row. The clipped region
   has height rows, including any shadow. paletteRGB6 points to 256 triples of
   channels 0..63, or NULL for solid-color rendering with a hard alpha cutoff.
   The optional shadow uses a one-pixel lower right offset and never bleeds out. */
void zhDraw(unsigned char* dest, int pitch, int maxWidth, int height,
    const char* utf8, int paletteIndex, int shadow, const unsigned char* paletteRGB6);
void zhDrawInk(unsigned char* dest, int pitch, int maxWidth, int height,
    const char* utf8, int paletteIndex, const unsigned char* paletteRGB6);
#ifdef __cplusplus
}
#endif
#endif
