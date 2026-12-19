// Native front end to the local builder. All user-selected paths are arguments.
#import <Cocoa/Cocoa.h>
#import <errno.h>
#import <sys/stat.h>
#import <unistd.h>

static NSString *const GameName = @"Fallout 2 中文版";
static NSString *const AppName = @"Fallout2-ZH.app";

static BOOL validGame(NSString *folder) {
    if (!folder.isAbsolutePath) return NO;
    NSFileManager *fm = NSFileManager.defaultManager;
    for (NSString *name in @[@"master.dat", @"critter.dat", @"patch000.dat"]) {
        NSString *path = [folder stringByAppendingPathComponent:name];
        struct stat st;
        if (stat(path.fileSystemRepresentation, &st) != 0 || !S_ISREG(st.st_mode) ||
            st.st_size == 0 || ![fm isReadableFileAtPath:path]) return NO;
    }
    return YES;
}

// Do not follow broken symlinks or mistake access failures for unused names.
// The builder does the final non-overwriting install.
static NSString *newOutput(NSString *parent) {
    if (!parent.isAbsolutePath) return nil;
    for (int n = 1; n < 10000; ++n) {
        NSString *name = n == 1 ? GameName : [NSString stringWithFormat:@"%@ (%d)", GameName, n];
        NSString *path = [parent stringByAppendingPathComponent:name];
        struct stat info;
        if (lstat(path.fileSystemRepresentation, &info) != 0)
            return errno == ENOENT ? path : nil;
    }
    return nil;
}

static double stageFraction(NSString *line) {
    NSScanner *s = [NSScanner scannerWithString:line];
    NSInteger i, total;
    if ([s scanString:@"[" intoString:NULL] && [s scanInteger:&i] &&
        [s scanString:@"/" intoString:NULL] && [s scanInteger:&total] &&
        [s scanString:@"]" intoString:NULL] && i >= 1 && i <= total)
        return (i - 0.5) / total;
    return -1;
}

typedef void (^LogLine)(NSString *);

static int runBuild(NSString *root, NSString *game, NSString *out, LogLine log) {
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:@"/usr/bin/python3"];
    task.currentDirectoryURL = [NSURL fileURLWithPath:root isDirectory:YES];
    task.arguments = @[@"-u", [root stringByAppendingPathComponent:@"build.py"],
                       @"--game", game, @"--output", out];
    task.standardInput = [NSFileHandle fileHandleWithNullDevice];
    NSPipe *pipe = [NSPipe pipe];
    task.standardOutput = pipe;
    task.standardError = pipe;
    NSError *error = nil;
    if (![task launchAndReturnError:&error]) {
        log(error.localizedDescription ?: @"无法启动构建程序。");
        return -1;
    }

    // Work off the main thread, draining both streams before waiting for exit.
    // Keep split UTF-8 characters together even if they span separate reads.
    NSMutableData *line = [NSMutableData data];
    uint8_t chunk[8192];
    for (;;) {
        ssize_t len = read(pipe.fileHandleForReading.fileDescriptor, chunk, sizeof(chunk));
        if (len < 0 && errno == EINTR) continue;
        if (len < 0) log(@"无法继续读取安装日志。");
        for (ssize_t i = 0; i <= MAX(0, len); i++) {
            if (i == len && len > 0) break;
            if (len > 0 && chunk[i] != '\n' && chunk[i] != '\r') {
                [line appendBytes:&chunk[i] length:1];
                if (line.length < 65536) continue;
            }
            if (line.length) {
                @autoreleasepool {
                    log([[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding] ?:
                        [[NSString alloc] initWithData:line encoding:NSISOLatin1StringEncoding]);
                    line.length = 0;
                }
            }
        }
        if (len <= 0) break;
    }
    [pipe.fileHandleForReading closeFile];
    [task waitUntilExit];
    return task.terminationStatus;
}

static NSColor *rgb(unsigned c) {
    return [NSColor colorWithSRGBRed:(c >> 16) / 255.0 green:((c >> 8) & 255) / 255.0
                                blue:(c & 255) / 255.0 alpha:1];
}

@interface Panel : NSView
@end
@implementation Panel
- (BOOL)isFlipped { return YES; }
- (void)drawRect:(NSRect)dirtyRect {
    [rgb(0x0a1713) setFill];
    NSRectFill(self.bounds);
    [rgb(0x10211b) setFill];
    for (int y = 0; y < 98; y += 4) NSRectFill(NSMakeRect(0, y, 688, 1));
    [rgb(0x37554a) setFill];
    NSRectFill(NSMakeRect(28, 99, 632, 1));
    [rgb(0x91f9ac) setFill];
    NSRectFill(NSMakeRect(28, 99, 97, 2));
    for (int i = 0; i < 5; ++i)
        NSRectFill(NSMakeRect(612 + i * 10, 73 - i * 6, 6, 8 + i * 6));
}
@end

static NSTextField *label(NSView *parent, NSRect frame, NSString *text, NSFont *font, unsigned color) {
    NSTextField *f = [NSTextField labelWithString:text];
    f.frame = frame;
    f.font = font;
    f.textColor = rgb(color);
    f.lineBreakMode = NSLineBreakByTruncatingMiddle;
    f.maximumNumberOfLines = 1;
    [parent addSubview:f];
    return f;
}

static NSFont *mono(CGFloat size) {
    return [NSFont monospacedSystemFontOfSize:size weight:NSFontWeightMedium];
}

@interface Launcher : NSObject <NSApplicationDelegate, NSWindowDelegate> {
    NSWindow *_window;
    NSTextField *_sourceField, *_outputField, *_status;
    NSButton *_pickGame, *_pickParent, *_action;
    NSProgressIndicator *_progress;
    NSTextView *_log;
    NSString *_game, *_parent, *_output;
    BOOL _running, _done;
}
@property(copy) NSString *root;
@end

@implementation Launcher
- (NSButton *)button:(NSRect)frame title:(NSString *)title action:(SEL)action {
    NSButton *b = [NSButton buttonWithTitle:title target:self action:action];
    b.frame = frame;
    b.bezelStyle = NSBezelStyleRounded;
    b.bezelColor = rgb(0x22533c);
    b.controlSize = NSControlSizeLarge;
    b.font = [NSFont systemFontOfSize:14 weight:NSFontWeightSemibold];
    [_window.contentView addSubview:b];
    return b;
}

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    NSMenu *menu = [NSMenu new];
    NSMenu *appMenu = [NSMenu new];
    [[menu addItemWithTitle:@"安装" action:nil keyEquivalent:@""] setSubmenu:appMenu];
    [appMenu addItemWithTitle:@"退出安装向导" action:@selector(terminate:) keyEquivalent:@"q"];
    NSMenu *edit = [NSMenu new];
    [[menu addItemWithTitle:@"编辑" action:nil keyEquivalent:@""] setSubmenu:edit];
    [edit addItemWithTitle:@"拷贝" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"全选" action:@selector(selectAll:) keyEquivalent:@"a"];
    NSApp.mainMenu = menu;
    NSRect frame = NSMakeRect(0, 0, 688, 578);
    _window = [[NSWindow alloc] initWithContentRect:frame
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable
        backing:NSBackingStoreBuffered defer:NO];
    _window.title = @"辐射 2 · 中文安装向导";
    _window.appearance = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
    _window.releasedWhenClosed = NO;
    _window.delegate = self;
    Panel *v = [[Panel alloc] initWithFrame:frame];
    _window.contentView = v;
    NSFont *body = [NSFont systemFontOfSize:14];
    NSFont *bold = [NSFont systemFontOfSize:14 weight:NSFontWeightSemibold];
    label(v, NSMakeRect(28, 21, 600, 21), @"FALLOUT 2   /   COMMUNITY EDITION   1.2.0    +    ZH   /   macOS", mono(12), 0x8bcc9f);
    label(v, NSMakeRect(26, 45, 550, 43), @"辐射 2   中文安装向导",
          [NSFont boldSystemFontOfSize:28], 0xb9ffcb);
    label(v, NSMakeRect(28, 119, 610, 24), @"01    英文原版游戏目录", bold, 0x94f3ae);
    _sourceField = label(v, NSMakeRect(28, 148, 510, 22), @"", body, 0xe1eee4);
    _pickGame = [self button:NSMakeRect(550, 133, 116, 40) title:@"选择原版…" action:@selector(choose:)];
    label(v, NSMakeRect(28, 176, 632, 22), @"请选择包含 master.dat、critter.dat 和 patch000.dat 的文件夹。", body, 0xacc5b9);
    label(v, NSMakeRect(28, 215, 610, 24), @"02    中文版安装位置", bold, 0x94f3ae);
    _outputField = label(v, NSMakeRect(28, 244, 510, 22), @"", body, 0xe1eee4);
    _pickParent = [self button:NSMakeRect(550, 229, 116, 40) title:@"更改位置…" action:@selector(choose:)];
    label(v, NSMakeRect(28, 272, 632, 22), @"将新建独立文件夹。同名时自动加编号，保留已有游戏和存档。", body, 0xacc5b9);
    label(v, NSMakeRect(28, 316, 632, 23), @"开始安装后，向导会自动下载 CE 源码、SDL2 和社区汉化包。", body, 0xe1eee4);
    label(v, NSMakeRect(28, 339, 632, 23), @"如果已把这三份文件放在项目的 sources 文件夹，向导会直接使用本地文件。", body, 0xacc5b9);
    _progress = [[NSProgressIndicator alloc] initWithFrame:NSMakeRect(28, 374, 632, 12)];
    _progress.style = NSProgressIndicatorStyleBar;
    _progress.indeterminate = NO;
    _progress.maxValue = 1;
    [v addSubview:_progress];

    NSScrollView *scroll = [[NSScrollView alloc] initWithFrame:NSMakeRect(28, 399, 632, 93)];
    scroll.hasVerticalScroller = YES;
    scroll.autohidesScrollers = YES;
    scroll.backgroundColor = rgb(0x040e0a);
    _log = [[NSTextView alloc] initWithFrame:NSMakeRect(0, 0, scroll.contentSize.width, 93)];
    _log.backgroundColor = scroll.backgroundColor;
    _log.textContainerInset = NSMakeSize(9, 7);
    _log.font = mono(12);
    _log.textColor = rgb(0x9fe5b2);
    _log.editable = NO;
    _log.selectable = YES;
    _log.verticallyResizable = YES;
    _log.autoresizingMask = NSViewWidthSizable;
    _log.textContainer.widthTracksTextView = YES;
    scroll.documentView = _log;
    [v addSubview:scroll];

    _status = label(v, NSMakeRect(28, 526, 438, 27), @"", bold, 0xa0f3b5);
    _action = [self button:NSMakeRect(475, 512, 191, 45) title:@"开始安装" action:@selector(start:)];
    _action.keyEquivalent = @"\r";
    _parent = [NSHomeDirectory() stringByAppendingPathComponent:@"Applications"];
    if (validGame(@"/Applications/Fallout 2")) _game = @"/Applications/Fallout 2";
    [self refresh];
    [self append:@"已就绪。你可以在这里查看和复制安装日志。"];
    [_window center];
    [_window makeKeyAndOrderFront:nil];
#if __MAC_OS_X_VERSION_MAX_ALLOWED >= 140000
    if (@available(macOS 14.0, *)) {
        [NSApp activate];
        return;
    }
#endif
    [NSApp activateIgnoringOtherApps:YES];
}

- (void)refresh {
    _output = newOutput(_parent);
    _sourceField.stringValue = _game.stringByAbbreviatingWithTildeInPath ?: @"尚未选择";
    _sourceField.toolTip = _game;
    _outputField.stringValue = _output.stringByAbbreviatingWithTildeInPath ?: @"请选择可用位置";
    _outputField.toolTip = _output;
    _status.textColor = rgb(0xa0f3b5);
    _status.stringValue = !_game ? @"请先选择原版游戏目录" : !_output ? @"请更改安装位置" : @"已找到原版游戏数据";
    _action.enabled = _game != nil && _output != nil;
    _progress.doubleValue = 0;
}

- (void)choose:(NSButton *)sender {
    if (_running || _done) return;
    BOOL source = sender == _pickGame;
    NSOpenPanel *dialog = [NSOpenPanel openPanel];
    dialog.canChooseDirectories = YES;
    dialog.canChooseFiles = NO;
    dialog.canCreateDirectories = !source;
    dialog.allowsMultipleSelection = NO;
    dialog.message = source ? @"选择含有三个 .dat 文件的英文游戏目录" : @"选择父文件夹，中文版会安装在其中的新目录里";
    dialog.prompt = @"选择";
    dialog.directoryURL = [NSURL fileURLWithPath:source ? (_game ?: @"/Applications") : _parent isDirectory:YES];
    [dialog beginSheetModalForWindow:_window completionHandler:^(NSModalResponse result) {
        if (result != NSModalResponseOK) return;
        NSString *path = dialog.URL.path;
        if (source) {
            self->_game = validGame(path) ? path : nil;
            if (!self->_game) [self append:@"未找到可读的原版数据。请检查是否选中了包含三个 .dat 文件的文件夹。"];
        } else self->_parent = path;
        [self refresh];
    }];
}

- (void)append:(NSString *)line {
    if (!line.length) return;
    double stage = stageFraction(line);
    if (stage >= 0 && _running) {
        _progress.doubleValue = stage;
        _status.stringValue = line;
    }
    NSTextStorage *output = _log.textStorage;
    [output appendAttributedString:[[NSAttributedString alloc]
        initWithString:[line stringByAppendingString:@"\n"]
        attributes:@{NSFontAttributeName:mono(12), NSForegroundColorAttributeName:rgb(0x9fe5b2)}]];
    if (output.length > 160000)
        [output deleteCharactersInRange:[output.string rangeOfComposedCharacterSequencesForRange:NSMakeRange(0, output.length - 120000)]];
    [_log scrollRangeToVisible:NSMakeRange(output.length, 0)];
}

- (void)setRunning:(BOOL)running {
    _running = running;
    _pickGame.enabled = _pickParent.enabled = !running && !_done;
    _action.enabled = !running;
    [_window standardWindowButton:NSWindowCloseButton].enabled = !running;
}

- (NSURL *)appURL {
    return [NSURL fileURLWithPath:[_output stringByAppendingPathComponent:AppName] isDirectory:YES];
}

- (void)start:(id)sender {
    if (_running) return;
    if (_done) {
        [NSWorkspace.sharedWorkspace activateFileViewerSelectingURLs:@[[self appURL]]];
        return;
    }
    if (!validGame(_game)) _game = nil;
    [self refresh];
    if (!_game || !_output) return;
    NSString *root = self.root, *game = _game, *output = _output;
    [self setRunning:YES];
    _action.title = @"正在安装…";
    _status.stringValue = @"正在准备安装…";
    _log.string = @"";
    [self append:[NSString stringWithFormat:@"安装位置   %@", output]];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        @autoreleasepool {
            int code = runBuild(root, game, output, ^(NSString *line) {
                dispatch_async(dispatch_get_main_queue(), ^{ [self append:line]; });
            });
            dispatch_async(dispatch_get_main_queue(), ^{ [self finish:code]; });
        }
    });
}

- (void)finish:(int)code {
    NSString *exe = [self.appURL.path stringByAppendingPathComponent:@"Contents/MacOS/Fallout2-ZH"];
    _done = code == 0 && [NSFileManager.defaultManager isExecutableFileAtPath:exe];
    [self setRunning:NO];
    if (_done) {
        _progress.doubleValue = 1;
        _action.title = @"在访达中显示";
        _status.stringValue = @"安装完成，双击 Fallout2-ZH 即可游玩";
        [self append:_status.stringValue];
    } else {
        _action.title = @"重新安装";
        _status.stringValue = @"安装失败，请查看上方日志";
        _status.textColor = rgb(0xffbf79);
        [self append:code == 0 ? @"目标目录中未找到可运行的 Fallout2-ZH.app。" :
          [NSString stringWithFormat:@"安装程序已退出，状态码 %d。", code]];
    }
}

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    if (!_running) return NSTerminateNow;
    [self append:@"安装仍在运行，请等待完成后再退出。"];
    return NSTerminateCancel;
}
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }
@end

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 2) return 2;
        NSString *root = [NSString stringWithUTF8String:argv[1]];
        if (!root.isAbsolutePath || ![NSFileManager.defaultManager
                isReadableFileAtPath:[root stringByAppendingPathComponent:@"build.py"]]) return 2;
        NSApplication *app = NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        __attribute__((objc_precise_lifetime)) Launcher *launcher = [Launcher new];
        launcher.root = root;
        app.delegate = launcher;
        [app run];
    }
    return 0;
}
