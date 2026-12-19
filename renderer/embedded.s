.section __TEXT,__const
.p2align 4
.globl _zhLexStart, _zhLexEnd
_zhLexStart:
.incbin "baked/zh/local.pak"
_zhLexEnd:
.p2align 4
.globl _zhMediaStart, _zhMediaEnd
_zhMediaStart:
.incbin "baked/media.bin"
_zhMediaEnd:
.p2align 4
.globl _zhAtlasStart, _zhAtlasEnd
_zhAtlasStart:
.incbin "baked/atlas.bin"
_zhAtlasEnd:
