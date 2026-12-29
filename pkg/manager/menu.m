// Hand menu actions back to Blood on the next main-thread turn.
#import <AppKit/AppKit.h>

@interface DFMenuTarget : NSObject
@property(nonatomic) NSInteger pending;
@end

@implementation DFMenuTarget
- (void)invoke:(NSMenuItem *)sender {
    self.pending = sender.tag;
    if (sender.tag != 3) {
        for (NSWindow *window in NSApp.windows) {
            if ([window.title isEqualToString:@"Downfyn"]) [window makeKeyAndOrderFront:nil];
        }
    }
}
@end

int32_t df_menu(void) {
    static DFMenuTarget *target;
    if (![NSThread isMainThread] || !NSApp.mainMenu.numberOfItems) return 0;
    if (!target) {
        target = [DFMenuTarget new];
        NSMenu *app = [NSApp.mainMenu itemAtIndex:0].submenu;
        [app insertItem:NSMenuItem.separatorItem atIndex:0];
        NSMenuItem *settings = [app insertItemWithTitle:@"Settings…" action:@selector(invoke:)
                                        keyEquivalent:@"," atIndex:0];
        settings.target = target;
        settings.tag = 3;

        NSMenuItem *item = [[NSMenuItem alloc] initWithTitle:@"File" action:nil keyEquivalent:@""];
        NSMenu *file = [[NSMenu alloc] initWithTitle:@"File"];
        NSArray *titles = @[@"Add Links…", @"Show Queue"];
        NSArray *keys = @[@"n", @"1"];
        for (NSInteger i = 0; i < 2; i++) {
            NSMenuItem *action = [[NSMenuItem alloc] initWithTitle:titles[i]
                action:@selector(invoke:) keyEquivalent:keys[i]];
            action.target = target;
            action.tag = i + 1;
            [file addItem:action];
        }
        item.submenu = file;
        [NSApp.mainMenu insertItem:item atIndex:1];
    }
    int32_t result = (int32_t)target.pending;
    target.pending = 0;
    return result;
}
