// AppKit owns the standard app, Edit, View and Window menus. Send File menu
// actions back to Blood at the next main-thread turn, without a foreign callback.
#import <AppKit/AppKit.h>

@interface DFMenuTarget : NSObject
@property(nonatomic) NSInteger pending;
@end

@implementation DFMenuTarget
- (void)invoke:(NSMenuItem *)sender {
    self.pending = sender.tag;
}
@end

int32_t df_menu(void) {
    static DFMenuTarget *target;
    if (![NSThread isMainThread] || !NSApp.mainMenu.numberOfItems) return 0;
    if (!target) {
        target = [DFMenuTarget new];
        NSMenuItem *item = [[NSMenuItem alloc] initWithTitle:@"File" action:nil keyEquivalent:@""];
        NSMenu *file = [[NSMenu alloc] initWithTitle:@"File"];
        NSArray *titles = @[@"Add Links…", @"Show Queue", @"Settings…"];
        NSArray *keys = @[@"n", @"1", @","];
        for (NSInteger i = 0; i < 3; i++) {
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
