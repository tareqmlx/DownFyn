// The host sets a specific appearance on the rendered window. Read the
// application's appearance instead, so System can follow changes under it.
#import <AppKit/AppKit.h>

static NSString *const appearanceKey = @"DownfynAppearance";
static NSString *const speedError = @"Enter a whole number from 0 to 1,048,576 KiB/s.";
typedef NS_ENUM(NSInteger, DFAppearance) { DFSystem, DFLight, DFDark };

static void applyAppearance(DFAppearance choice) {
    NSAppearanceName name = choice == DFLight ? NSAppearanceNameAqua :
                            choice == DFDark ? NSAppearanceNameDarkAqua : nil;
    NSApp.appearance = name ? [NSAppearance appearanceNamed:name] : nil;
}

int32_t df_light(void) {
    @autoreleasepool {
        static dispatch_once_t once;
        dispatch_once(&once, ^{
            [NSApplication sharedApplication];
            applyAppearance([NSUserDefaults.standardUserDefaults integerForKey:appearanceKey]);
        });
        NSAppearanceName match = [NSApp.effectiveAppearance bestMatchFromAppearancesWithNames:
            @[NSAppearanceNameAqua, NSAppearanceNameDarkAqua]];
        return [match isEqualToString:NSAppearanceNameAqua];
    }
}

// Draw the same miniature queue in each appearance. A split preview
// distinguishes System, even when the current system choice changes.
static void fill(NSRect rect, CGFloat radius, NSColor *color) {
    [color setFill];
    [[NSBezierPath bezierPathWithRoundedRect:rect xRadius:radius yRadius:radius] fill];
}

static void drawQueue(BOOL dark) {
    NSColor *top = dark ? [NSColor colorWithSRGBRed:0.14 green:0.22 blue:0.46 alpha:1]
                        : [NSColor colorWithSRGBRed:0.46 green:0.68 blue:1 alpha:1];
    NSColor *bottom = dark ? [NSColor colorWithSRGBRed:0.07 green:0.53 blue:0.61 alpha:1]
                           : [NSColor colorWithSRGBRed:0.34 green:0.86 blue:0.77 alpha:1];
    [[[NSGradient alloc] initWithStartingColor:bottom endingColor:top]
        drawInRect:NSMakeRect(5, 5, 104, 65) angle:60];
    NSColor *paper = [NSColor colorWithWhite:dark ? 0.17 : 1 alpha:1];
    NSColor *line = [NSColor colorWithWhite:dark ? 0.37 : 0.85 alpha:1];
    fill(NSMakeRect(16, 13, 82, 48), 5, [NSColor colorWithWhite:0 alpha:0.14]);
    fill(NSMakeRect(16, 14, 82, 48), 5, paper);
    for (int i = 0; i < 3; i++) fill(NSMakeRect(21 + i * 5, 55, 3, 3), 1.5, line);
    fill(NSMakeRect(16, 51, 82, 1), 0, line);
    for (int i = 0; i < 2; i++) {
        CGFloat y = 38 - i * 16;
        fill(NSMakeRect(23, y, 9, 9), 2, line);
        fill(NSMakeRect(37, y + 6, 27 + i * 12, 3), 1.5, [NSColor colorWithWhite:dark ? 0.87 : 0.35 alpha:1]);
        fill(NSMakeRect(37, y, 53, 3), 1.5, line);
        fill(NSMakeRect(37, y, 38 - i * 19, 3), 1.5, NSColor.systemBlueColor);
    }
}

static NSImage *preview(DFAppearance choice, BOOL selected) {
    return [NSImage imageWithSize:NSMakeSize(114, 75) flipped:NO drawingHandler:^BOOL(NSRect rect) {
        if (selected) {
            NSBezierPath *ring = [NSBezierPath bezierPathWithRoundedRect:NSInsetRect(rect, 1.5, 1.5)
                                                                xRadius:10 yRadius:10];
            ring.lineWidth = 3;
            [NSColor.controlAccentColor setStroke];
            [ring stroke];
        }
        [[NSBezierPath bezierPathWithRoundedRect:NSInsetRect(rect, 5, 5) xRadius:7 yRadius:7] addClip];
        drawQueue(choice == DFDark);
        if (choice == DFSystem) {
            NSRectClip(NSMakeRect(57, 0, 57, 75));
            drawQueue(YES);
        }
        return YES;
    }];
}

static NSTextField *label(NSString *title, BOOL heading) {
    NSTextField *field = [NSTextField labelWithString:title];
    if (heading) field.font = [NSFont systemFontOfSize:13 weight:NSFontWeightSemibold];
    return field;
}

static NSStackView *row(NSArray<NSView *> *views) {
    NSStackView *stack = [NSStackView stackViewWithViews:views];
    stack.orientation = NSUserInterfaceLayoutOrientationHorizontal;
    stack.alignment = NSLayoutAttributeCenterY;
    stack.spacing = 8;
    return stack;
}

static NSStackView *setting(NSString *title, NSControl *control, NSString *hint) {
    control.accessibilityLabel = title;
    NSView *text = label(title, NO);
    if (hint) {
        NSTextField *help = label(hint, NO);
        help.font = [NSFont systemFontOfSize:11];
        help.textColor = NSColor.secondaryLabelColor;
        control.accessibilityHelp = hint;
        NSStackView *lines = [NSStackView stackViewWithViews:@[text, help]];
        lines.orientation = NSUserInterfaceLayoutOrientationVertical;
        lines.alignment = NSLayoutAttributeLeading;
        lines.spacing = 2;
        text = lines;
    }
    return row(@[text, [NSView new], control]);
}

static NSBox *group(NSArray<NSView *> *rows) {
    NSBox *box = [NSBox new];
    box.boxType = NSBoxCustom;
    box.borderColor = [NSColor.labelColor colorWithAlphaComponent:0.11];
    box.fillColor = [NSColor.labelColor colorWithAlphaComponent:0.035];
    box.cornerRadius = 10;
    box.borderWidth = 1;
    box.titlePosition = NSNoTitle;
    box.contentViewMargins = NSZeroSize;
    NSStackView *stack = [NSStackView new];
    stack.orientation = NSUserInterfaceLayoutOrientationVertical;
    stack.alignment = NSLayoutAttributeLeading;
    stack.spacing = 11;
    stack.edgeInsets = NSEdgeInsetsMake(12, 15, 12, 15);
    for (NSView *view in rows) {
        if (stack.arrangedSubviews.count) {
            NSBox *separator = [NSBox new];
            separator.boxType = NSBoxSeparator;
            [stack addArrangedSubview:separator];
        }
        [stack addArrangedSubview:view];
    }
    for (NSView *child in stack.arrangedSubviews)
        [child.widthAnchor constraintEqualToAnchor:stack.widthAnchor constant:-30].active = YES;
    box.contentView = stack;
    return box;
}

@interface DFSettings : NSWindowController <NSTextFieldDelegate, NSWindowDelegate>
@property NSArray<NSButton *> *choices;
@property NSSwitch *motion;
@property NSPopUpButton *jobs;
@property NSTextField *speed;
@property NSTextField *status;
@property BOOL changed;
@property BOOL invalid;
@end

@implementation DFSettings
- (instancetype)init {
    NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 480, 430)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable backing:NSBackingStoreBuffered defer:NO];
    self = [super initWithWindow:window];
    if (!self) return nil;
    window.title = @"Settings";
    window.releasedWhenClosed = NO;
    window.delegate = self;
    window.collectionBehavior = NSWindowCollectionBehaviorFullScreenAuxiliary;

    NSMutableArray *choices = [NSMutableArray array];
    for (NSString *name in @[@"System", @"Light", @"Dark"]) {
        NSButton *button = [NSButton buttonWithTitle:name target:self action:@selector(choose:)];
        button.tag = choices.count;
        button.bordered = NO;
        button.imagePosition = NSImageAbove;
        button.imageScaling = NSImageScaleNone;
        button.accessibilityLabel = name;
        [choices addObject:button];
    }
    self.choices = choices;
    [self updateChoices];
    NSStackView *picker = row(choices);
    picker.distribution = NSStackViewDistributionFillEqually;
    self.choices.firstObject.toolTip = @"Follow the appearance set in macOS.";
    self.choices.firstObject.accessibilityHelp = self.choices.firstObject.toolTip;

    self.motion = [NSSwitch new];
    self.motion.target = self;
    self.motion.action = @selector(edit:);
    self.jobs = [[NSPopUpButton alloc] initWithFrame:NSZeroRect pullsDown:NO];
    for (int i = 1; i <= 10; i++) [self.jobs addItemWithTitle:@(i).stringValue];
    [self.jobs.widthAnchor constraintEqualToConstant:72].active = YES;
    self.jobs.target = self;
    self.jobs.action = @selector(edit:);
    self.speed = [NSTextField textFieldWithString:@"0"];
    self.speed.alignment = NSTextAlignmentRight;
    self.speed.delegate = self;
    [self.speed.widthAnchor constraintEqualToConstant:90].active = YES;
    NSStackView *rate = setting(@"Bandwidth limit", self.speed, @"Enter 0 for unlimited bandwidth.");
    [rate addArrangedSubview:label(@"KiB/s", NO)];

    NSBox *appearance = group(@[picker, setting(@"Reduce motion", self.motion, nil)]);
    NSBox *downloads = group(@[setting(@"Simultaneous downloads", self.jobs, nil), rate]);
    NSButton *info = [NSButton buttonWithImage:[NSImage imageWithSystemSymbolName:@"info.circle"
        accessibilityDescription:@"About this build"] target:self action:@selector(buildInfo:)];
    info.bordered = NO;
    info.toolTip = @"About this build";
    self.status = label(@"", NO);
    self.status.font = [NSFont systemFontOfSize:11];
    self.status.textColor = NSColor.secondaryLabelColor;

    NSStackView *content = [NSStackView stackViewWithViews:@[label(@"Appearance", YES), appearance,
        label(@"Downloads", YES), downloads, row(@[self.status, [NSView new], info])]];
    content.orientation = NSUserInterfaceLayoutOrientationVertical;
    content.alignment = NSLayoutAttributeLeading;
    for (NSView *child in @[appearance, downloads, content.arrangedSubviews.lastObject])
        [child.widthAnchor constraintEqualToAnchor:content.widthAnchor constant:-44].active = YES;
    content.edgeInsets = NSEdgeInsetsMake(18, 22, 14, 22);
    content.spacing = 8;
    [content setCustomSpacing:20 afterView:appearance];
    [content.widthAnchor constraintEqualToConstant:480].active = YES;
    [window setContentSize:content.fittingSize];
    window.contentView = content;
    window.initialFirstResponder = self.choices.firstObject;
    [window center];
    [window setFrameAutosaveName:@"Downfyn Settings"];
    return self;
}

- (void)updateChoices {
    NSInteger choice = [NSUserDefaults.standardUserDefaults integerForKey:appearanceKey];
    if (choice != DFLight && choice != DFDark) choice = DFSystem;
    for (NSButton *button in self.choices) {
        BOOL selected = choice == button.tag;
        button.image = preview(button.tag, selected);
        button.state = selected ? NSControlStateValueOn : NSControlStateValueOff;
        button.accessibilitySelected = selected;
    }
}

- (void)choose:(NSButton *)sender {
    [NSUserDefaults.standardUserDefaults setInteger:sender.tag forKey:appearanceKey];
    applyAppearance(sender.tag);
    [self updateChoices];
}

- (void)buildInfo:(id)sender {
    NSAlert *info = [NSAlert new];
    info.messageText = @"About this build";
    info.informativeText = @"Downfyn accepts local HTTP and HTTPS test links. It supports SHA-256, a fallback mirror, Metalink 4 and test HTTPS tokens. Each file uses one connection.\n\nExternal sites, FTP, SFTP, peer sharing and magnets are disabled. Control is local and the helper polls without WebSockets. Quitting stops transfers. Install updates manually.";
    [info beginSheetModalForWindow:self.window completionHandler:nil];
}

- (void)edit:(id)sender {
    // An AppKit switch or pop-up can leave the field editor active.
    [self.window makeFirstResponder:nil];
    self.changed = YES;
}

- (void)controlTextDidEndEditing:(NSNotification *)notification {
    NSString *text = self.speed.stringValue;
    NSCharacterSet *invalid = [[NSCharacterSet characterSetWithCharactersInString:@"0123456789"] invertedSet];
    self.invalid = !text.length || [text rangeOfCharacterFromSet:invalid].location != NSNotFound
                   || text.integerValue > 1048576;
    if (!self.invalid) self.changed = YES;
    else NSAccessibilityPostNotificationWithUserInfo(self.window, NSAccessibilityAnnouncementRequestedNotification,
        @{NSAccessibilityAnnouncementKey: speedError,
          NSAccessibilityPriorityKey: @(NSAccessibilityPriorityHigh)});
}

- (BOOL)windowShouldClose:(NSWindow *)window {
    [window makeFirstResponder:nil];
    if (self.invalid && self.speed.enabled) {
        [self.speed selectText:nil];
        return NO;
    }
    return YES;
}

- (void)cancelOperation:(id)sender {
    [self.speed abortEditing];
    if (self.invalid) {
        self.speed.stringValue = @"0";
        self.invalid = NO;
    }
    [self.window performClose:sender];
}
@end

// Exchange only committed values on the main thread. The Blood worker
// remains the sole owner of the saved limits and the transfer engine.
int32_t df_settings(int32_t show, int32_t ready, uint64_t *values, size_t count) {
    static DFSettings *controller;
    if (count != 3) return 0;
    @autoreleasepool {
        if (show > 0 && !controller) controller = [DFSettings new];
        if (!controller) return 0;
        if (show < 0 && controller.window.visible) [controller.window orderOut:nil];
        if (show <= 0 && !controller.window.visible && !controller.changed) return 0;
        BOOL enabled = ready > 0;
        if (controller.jobs.enabled != enabled) {
            controller.jobs.enabled = controller.motion.enabled = controller.speed.enabled = enabled;
        }
        NSString *status = controller.invalid ? speedError :
            ready < 0 ? @"Download settings are unavailable until the queue is ready." :
            ready == 2 ? @"Couldn’t save changes. Try again." : @"";
        if (![status isEqualToString:controller.status.stringValue]) {
            controller.status.stringValue = status;
            controller.status.textColor = controller.invalid || ready == 2 ?
                NSColor.systemRedColor : NSColor.secondaryLabelColor;
        }
        if (enabled && !controller.changed) {
            if (controller.jobs.indexOfSelectedItem != (NSInteger)values[0] - 1)
                [controller.jobs selectItemAtIndex:values[0] - 1];
            if (!controller.invalid && !controller.speed.currentEditor &&
                controller.speed.integerValue != (NSInteger)values[1])
                controller.speed.stringValue = @(values[1]).stringValue;
            if (controller.motion.state != (NSInteger)values[2])
                controller.motion.state = values[2] ? NSControlStateValueOn : NSControlStateValueOff;
        }
        if (show > 0) [controller.window makeKeyAndOrderFront:nil];
        if (controller.changed && enabled) {
            controller.changed = NO;
            uint64_t jobs = controller.jobs.indexOfSelectedItem + 1;
            uint64_t speed = controller.invalid ? values[1] : controller.speed.integerValue;
            uint64_t reduced = controller.motion.state == NSControlStateValueOn;
            if (jobs == values[0] && speed == values[1] && reduced == values[2]) return 0;
            values[0] = jobs;
            values[1] = speed;
            values[2] = reduced;
            return 1;
        }
    }
    return 0;
}
