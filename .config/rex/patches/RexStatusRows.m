// Paints Rex sidebar rows by agent status.
//
// Rex shows a working agent as three small dots and a finished agent as a small
// blue dot. Both are hard to notice in a long sidebar. This library hooks the
// sidebar row view, reads which of those status views is showing, and fills the
// row with a rounded background in the active theme's colors: yellow (ANSI 3,
// the Herdr accent) while the agent works and blue (ANSI 4) once it finishes
// and nobody has looked at it yet.
//
// A finished row is "unseen" only when it went from working to done while it
// was not the selected row of the active Rex window. Selecting the row clears
// it. Rows that were already done when Rex started count as seen, so old
// sessions stay plain.
//
// Rex is a stripped Swift app, so the library never reads Swift stored
// properties. It only looks at the row's subviews by class name, which keeps it
// safe when a Rex update changes the row's memory layout. When Rex renames the
// classes, the hooks are skipped and Rex runs unchanged.
//
// Settings live in Rex's own defaults domain (com.superlogical.rex):
//   RexStatusRows.enabled          bool,  default YES
//   RexStatusRows.workingANSI      int,   default 3 (yellow)
//   RexStatusRows.doneANSI         int,   default 4 (blue)
//   RexStatusRows.workingAlpha     float, default 0.30
//   RexStatusRows.doneAlpha        float, default 0.38
//   RexStatusRows.pulseWorking     bool,  default YES
//   RexStatusRows.cornerRadius     float, default 10
//   RexStatusRows.insetX           float, default 6
//   RexStatusRows.insetY           float, default 2
//   RexStatusRows.includeTabBar    bool,  default NO
//   RexStatusRows.debug            bool,  default NO (also REX_STATUS_ROWS_DEBUG=1)
// Debug output goes to ~/Library/Logs/RexStatusRows.log.

#import <AppKit/AppKit.h>
#import <QuartzCore/QuartzCore.h>
#import <objc/runtime.h>

typedef NS_ENUM(NSInteger, RSRState) {
    RSRStateUnknown = -1,
    RSRStateIdle = 0,
    RSRStateWorking = 1,
    RSRStateDone = 2,
};

// Decides whether a finished row still needs attention. Exported so the
// state rule can be tested without Rex.
__attribute__((visibility("default"))) int RexStatusRowsNextUnseen(int previous, int current, int wasUnseen,
                                                                    int seenNow);
int RexStatusRowsNextUnseen(int previous, int current, int wasUnseen, int seenNow) {
    if (current != RSRStateDone || seenNow) {
        return 0;
    }
    if (previous == RSRStateWorking) {
        return 1;
    }
    return previous == RSRStateDone && wasUnseen;
}

static NSString *const RSRLayerName = @"RexStatusRowsBackground";
static NSString *const RSRPulseKey = @"RexStatusRowsPulse";
static const char *const RSRTabItemClass = "_TtCE8RexMacOSO9RexShared9Workspace11TabItemView";
static const char *const RSRIndicatorClass = "_TtCE8RexMacOSO9RexShared9Workspace22TabStatusIndicatorView";
static const char *const RSRDotClass = "_TtCE8RexMacOSO9RexShared9Workspace16TabStatusDotView";
static const char *const RSRSidebarClasses[] = {
    "_TtCE8RexMacOSO9RexShared9Workspace11SidebarView",
    "_TtCE8RexMacOSO9RexShared9Workspace15SidebarListView",
    "_TtCE8RexMacOSO9RexShared9Workspace17SidebarScrollView",
};

static Class RSRTabItem;
static Class RSRIndicator;
static Class RSRDot;
static Class RSRSidebar[3];
static NSHashTable<NSView *> *RSRRows;
static NSMapTable<NSView *, NSNumber *> *RSRLastStates;
// Keyed by row title, because Rex recycles row views between sessions.
static NSMutableDictionary<NSString *, NSNumber *> *RSRTitleStates;
static NSMutableSet<NSString *> *RSRUnseenTitles;
static ptrdiff_t RSRSelectedOffset = -1;
static NSTimer *RSRTimer;
static BOOL RSRDebug;

static NSColor *RSRWorkingColor;
static NSColor *RSRDoneColor;
static NSData *RSRThemeData;
static NSString *RSRThemeID;

#pragma mark - Logging

static void RSRLog(NSString *format, ...) NS_FORMAT_FUNCTION(1, 2);
static void RSRLog(NSString *format, ...) {
    if (!RSRDebug) {
        return;
    }
    va_list args;
    va_start(args, format);
    NSString *message = [[NSString alloc] initWithFormat:format arguments:args];
    va_end(args);

    NSString *path = [NSHomeDirectory() stringByAppendingPathComponent:@"Library/Logs/RexStatusRows.log"];
    NSString *line = [NSString stringWithFormat:@"%@ %@\n", [NSDate date], message];
    NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:path];
    if (!handle) {
        [[NSFileManager defaultManager] createFileAtPath:path contents:nil attributes:nil];
        handle = [NSFileHandle fileHandleForWritingAtPath:path];
    }
    [handle seekToEndOfFile];
    [handle writeData:[line dataUsingEncoding:NSUTF8StringEncoding]];
    [handle closeFile];
}

#pragma mark - Settings

static NSUserDefaults *RSRDefaults(void) {
    return [NSUserDefaults standardUserDefaults];
}

static BOOL RSRBool(NSString *key, BOOL fallback) {
    id value = [RSRDefaults() objectForKey:key];
    return value ? [value boolValue] : fallback;
}

static double RSRDouble(NSString *key, double fallback) {
    id value = [RSRDefaults() objectForKey:key];
    return value ? [value doubleValue] : fallback;
}

static NSInteger RSRInteger(NSString *key, NSInteger fallback) {
    id value = [RSRDefaults() objectForKey:key];
    return value ? [value integerValue] : fallback;
}

#pragma mark - Theme colors

static BOOL RSRUsesDarkTheme(void) {
    NSString *appearance = [RSRDefaults() stringForKey:@"Workspace.appearance"];
    if ([appearance isEqualToString:@"dark"]) {
        return YES;
    }
    if ([appearance isEqualToString:@"light"]) {
        return NO;
    }
    NSAppearanceName match = [NSApp.effectiveAppearance
        bestMatchFromAppearancesWithNames:@[ NSAppearanceNameAqua, NSAppearanceNameDarkAqua ]];
    return [match isEqualToString:NSAppearanceNameDarkAqua];
}

static NSColor *RSRColorFromJSON(id json) {
    if (![json isKindOfClass:[NSDictionary class]]) {
        return nil;
    }
    NSDictionary *color = json;
    return [NSColor colorWithSRGBRed:[color[@"red"] doubleValue]
                               green:[color[@"green"] doubleValue]
                                blue:[color[@"blue"] doubleValue]
                               alpha:1.0];
}

static NSColor *RSRPaletteColor(NSDictionary *palette, NSInteger index) {
    id overrides = palette[@"paletteOverrides"];
    if ([overrides isKindOfClass:[NSDictionary class]]) {
        NSColor *override = RSRColorFromJSON(overrides[[@(index) stringValue]]);
        if (override) {
            return override;
        }
    }
    id ansi = palette[@"ansi"];
    if ([ansi isKindOfClass:[NSArray class]] && index >= 0 && index < (NSInteger)[ansi count]) {
        return RSRColorFromJSON(ansi[index]);
    }
    return nil;
}

// Rex stores imported themes as JSON in Workspace.customThemes. Built-in
// themes are not stored there, so they fall back to the system colors.
static void RSRRefreshThemeColors(void) {
    NSString *themeID = [RSRDefaults() stringForKey:RSRUsesDarkTheme() ? @"Workspace.darkThemeID"
                                                                       : @"Workspace.lightThemeID"];
    id rawThemes = [RSRDefaults() objectForKey:@"Workspace.customThemes"];
    NSData *themeData = [rawThemes isKindOfClass:[NSData class]] ? rawThemes
                        : [rawThemes isKindOfClass:[NSString class]]
                            ? [(NSString *)rawThemes dataUsingEncoding:NSUTF8StringEncoding]
                            : nil;
    if (RSRWorkingColor && [themeID isEqual:RSRThemeID] && [themeData isEqual:RSRThemeData]) {
        return;
    }
    RSRThemeID = [themeID copy];
    RSRThemeData = [themeData copy];

    NSDictionary *palette = nil;
    if (themeData && themeID) {
        id themes = [NSJSONSerialization JSONObjectWithData:themeData options:0 error:nil];
        if ([themes isKindOfClass:[NSArray class]]) {
            for (id theme in themes) {
                if ([theme isKindOfClass:[NSDictionary class]] && [theme[@"id"] isEqual:themeID]) {
                    id candidate = theme[@"palette"];
                    palette = [candidate isKindOfClass:[NSDictionary class]] ? candidate : nil;
                    break;
                }
            }
        }
    }

    NSInteger workingIndex = RSRInteger(@"RexStatusRows.workingANSI", 3);
    NSInteger doneIndex = RSRInteger(@"RexStatusRows.doneANSI", 4);
    RSRWorkingColor = RSRPaletteColor(palette, workingIndex) ?: [NSColor systemYellowColor];
    RSRDoneColor = RSRPaletteColor(palette, doneIndex) ?: [NSColor systemBlueColor];
    RSRLog(@"theme %@ palette=%@ working=%@ done=%@", themeID, palette ? @"custom" : @"system",
           RSRWorkingColor, RSRDoneColor);
}

#pragma mark - Row inspection

static BOOL RSRIsVisible(NSView *view) {
    if (!view || view.window == nil || view.isHiddenOrHasHiddenAncestor) {
        return NO;
    }
    if (view.alphaValue < 0.05 || NSWidth(view.frame) < 1 || NSHeight(view.frame) < 1) {
        return NO;
    }
    CALayer *layer = view.layer;
    return layer == nil || (!layer.hidden && layer.opacity >= 0.05);
}

static void RSRFindStatusViews(NSView *root, NSView **indicator, NSView **dot, NSInteger depth) {
    if (depth > 5) {
        return;
    }
    for (NSView *child in root.subviews) {
        if (RSRIndicator && !*indicator && [child isKindOfClass:RSRIndicator]) {
            *indicator = child;
        } else if (RSRDot && !*dot && [child isKindOfClass:RSRDot]) {
            *dot = child;
        }
        RSRFindStatusViews(child, indicator, dot, depth + 1);
    }
}

static BOOL RSRIsInSidebar(NSView *row) {
    for (NSView *view = row.superview; view; view = view.superview) {
        for (size_t index = 0; index < sizeof(RSRSidebar) / sizeof(RSRSidebar[0]); index++) {
            if (RSRSidebar[index] && [view isKindOfClass:RSRSidebar[index]]) {
                return YES;
            }
        }
    }
    return NO;
}

static NSString *RSRTitle(NSView *row) {
    NSMutableArray<NSView *> *queue = [row.subviews mutableCopy];
    while (queue.count) {
        NSView *view = queue.firstObject;
        [queue removeObjectAtIndex:0];
        if ([view isKindOfClass:[NSTextField class]] && [(NSTextField *)view stringValue].length) {
            return [(NSTextField *)view stringValue];
        }
        [queue addObjectsFromArray:view.subviews];
    }
    return @"?";
}

static NSString *RSRDescribeLayer(CALayer *layer, NSInteger depth) {
    if (!layer || depth > 2) {
        return @"";
    }
    NSMutableString *text = [NSMutableString
        stringWithFormat:@"[%@ hidden=%d opacity=%.2f bounds=%@ bg=%@ scale=%.2f anim=%@", layer.class,
                         layer.hidden, layer.opacity, NSStringFromRect(layer.bounds),
                         layer.backgroundColor ? [NSColor colorWithCGColor:layer.backgroundColor] : @"nil",
                         layer.transform.m11,
                         [layer.animationKeys componentsJoinedByString:@","] ?: @""];
    if ([layer isKindOfClass:[CAShapeLayer class]]) {
        CGColorRef fill = [(CAShapeLayer *)layer fillColor];
        [text appendFormat:@" fill=%@", fill ? [NSColor colorWithCGColor:fill] : @"nil"];
    }
    for (CALayer *sublayer in layer.sublayers) {
        [text appendString:RSRDescribeLayer(sublayer, depth + 1)];
    }
    [text appendString:@"]"];
    return text;
}

static NSString *RSRDescribe(NSView *view) {
    if (!view) {
        return @"none";
    }
    return [NSString stringWithFormat:@"visible=%d hidden=%d alpha=%.2f frame=%@ subviews=%lu layer=%@",
                                      RSRIsVisible(view), view.isHiddenOrHasHiddenAncestor, view.alphaValue,
                                      NSStringFromRect(view.frame), (unsigned long)view.subviews.count,
                                      RSRDescribeLayer(view.layer, 0)];
}

static RSRState RSRStateForRow(NSView *row) {
    NSView *indicator = nil;
    NSView *dot = nil;
    RSRFindStatusViews(row, &indicator, &dot, 0);
    RSRState state = RSRStateIdle;
    if (RSRIsVisible(indicator)) {
        state = RSRStateWorking;
    } else if (RSRIsVisible(dot)) {
        state = RSRStateDone;
    }

    if (RSRDebug) {
        NSNumber *last = [RSRLastStates objectForKey:row];
        if (!last || last.integerValue != state) {
            RSRLog(@"row %p '%@' state=%ld indicator={%@} dot={%@}", row, RSRTitle(row), (long)state,
                   RSRDescribe(indicator), RSRDescribe(dot));
        }
    }
    [RSRLastStates setObject:@(state) forKey:row];
    return state;
}

#pragma mark - Seen state

static BOOL RSRIsSelected(NSView *row) {
    if (RSRSelectedOffset < 0) {
        return NO;
    }
    return *((const uint8_t *)(__bridge void *)row + RSRSelectedOffset) != 0;
}

static BOOL RSRIsBeingWatched(NSView *row) {
    return NSApp.isActive && row.window.isKeyWindow && RSRIsSelected(row);
}

// Updates the title's seen state and returns whether the row should be blue.
static BOOL RSRUpdateUnseen(NSView *row, RSRState state) {
    NSString *title = RSRTitle(row);
    NSNumber *previous = RSRTitleStates[title];
    BOOL watched = RSRIsBeingWatched(row);
    BOOL wasUnseen = [RSRUnseenTitles containsObject:title];
    BOOL unseen = RexStatusRowsNextUnseen(previous ? (int)previous.integerValue : RSRStateUnknown, (int)state,
                                          wasUnseen, watched) != 0;
    RSRTitleStates[title] = @(state);
    if (unseen) {
        [RSRUnseenTitles addObject:title];
    } else {
        [RSRUnseenTitles removeObject:title];
    }
    if (unseen != wasUnseen) {
        RSRLog(@"'%@' unseen=%d (previous=%@ state=%ld selected=%d watched=%d)", title, unseen, previous,
               (long)state, RSRIsSelected(row), watched);
    }
    return unseen;
}

static void RSRDumpTree(NSView *view, NSInteger depth, NSMutableString *out) {
    if (depth > 8) {
        return;
    }
    [out appendFormat:@"\n%*s%s frame=%@ hidden=%d alpha=%.2f layer=%@", (int)depth * 2, "",
                      class_getName(view.class), NSStringFromRect(view.frame), view.isHidden, view.alphaValue,
                      RSRDescribeLayer(view.layer, 0)];
    for (NSView *child in view.subviews) {
        RSRDumpTree(child, depth + 1, out);
    }
}

static void RSRDumpRows(void) {
    for (NSView *row in RSRRows.allObjects) {
        if (!row.window) {
            continue;
        }
        NSMutableString *out = [NSMutableString string];
        RSRDumpTree(row, 0, out);
        RSRLog(@"DUMP '%@' selected=%d%@", RSRTitle(row), RSRIsSelected(row), out);
    }
}

#pragma mark - Painting

static CALayer *RSRBackgroundLayer(NSView *row, BOOL create) {
    for (CALayer *layer in row.layer.sublayers) {
        if ([layer.name isEqualToString:RSRLayerName]) {
            return layer;
        }
    }
    if (!create) {
        return nil;
    }
    CALayer *layer = [CALayer layer];
    layer.name = RSRLayerName;
    layer.zPosition = -1000;
    layer.actions = @{ @"bounds" : [NSNull null], @"position" : [NSNull null], @"frame" : [NSNull null] };
    [row.layer insertSublayer:layer atIndex:0];
    return layer;
}

static void RSRPaintRow(NSView *row) {
    BOOL eligible = RSRBool(@"RexStatusRows.enabled", YES) &&
                    (RSRBool(@"RexStatusRows.includeTabBar", NO) || RSRIsInSidebar(row));
    RSRState state = eligible ? RSRStateForRow(row) : RSRStateIdle;
    if (eligible && !RSRUpdateUnseen(row, state) && state == RSRStateDone) {
        state = RSRStateIdle;
    }
    CALayer *layer = RSRBackgroundLayer(row, state != RSRStateIdle && row.layer != nil);
    if (!layer) {
        return;
    }
    if (state == RSRStateIdle) {
        [layer removeAllAnimations];
        layer.hidden = YES;
        return;
    }

    RSRRefreshThemeColors();
    CGFloat insetX = RSRDouble(@"RexStatusRows.insetX", 6);
    CGFloat insetY = RSRDouble(@"RexStatusRows.insetY", 2);
    NSColor *base = state == RSRStateWorking ? RSRWorkingColor : RSRDoneColor;
    double alpha = state == RSRStateWorking ? RSRDouble(@"RexStatusRows.workingAlpha", 0.30)
                                            : RSRDouble(@"RexStatusRows.doneAlpha", 0.38);

    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    layer.hidden = NO;
    layer.frame = NSInsetRect(row.bounds, insetX, insetY);
    layer.cornerRadius = RSRDouble(@"RexStatusRows.cornerRadius", 10);
    layer.cornerCurve = kCACornerCurveContinuous;
    layer.backgroundColor = [base colorWithAlphaComponent:alpha].CGColor;
    layer.borderWidth = 1;
    layer.borderColor = [base colorWithAlphaComponent:MIN(1.0, alpha + 0.25)].CGColor;
    [CATransaction commit];

    BOOL pulse = state == RSRStateWorking && RSRBool(@"RexStatusRows.pulseWorking", YES) &&
                 !NSWorkspace.sharedWorkspace.accessibilityDisplayShouldReduceMotion;
    if (pulse && ![layer animationForKey:RSRPulseKey]) {
        CABasicAnimation *animation = [CABasicAnimation animationWithKeyPath:@"opacity"];
        animation.fromValue = @1.0;
        animation.toValue = @0.55;
        animation.duration = 1.1;
        animation.autoreverses = YES;
        animation.repeatCount = HUGE_VALF;
        animation.timingFunction = [CAMediaTimingFunction functionWithName:kCAMediaTimingFunctionEaseInEaseOut];
        animation.removedOnCompletion = NO;
        [layer addAnimation:animation forKey:RSRPulseKey];
    } else if (!pulse) {
        [layer removeAnimationForKey:RSRPulseKey];
    }
}

static void RSRPaintAllRows(void) {
    for (NSView *row in RSRRows.allObjects) {
        if (row.window) {
            RSRPaintRow(row);
        }
    }
}

#pragma mark - Hooks

static void RSRHookVoidMethod(Class cls, SEL selector) {
    Method method = class_getInstanceMethod(cls, selector);
    if (!method) {
        return;
    }
    // Calling the inherited implementation directly is the same as calling super
    // when the row class does not override the method itself.
    void (*original)(id, SEL) = (void (*)(id, SEL))method_getImplementation(method);
    IMP replacement = imp_implementationWithBlock(^(NSView *row) {
        original(row, selector);
        [RSRRows addObject:row];
        RSRPaintRow(row);
    });
    class_replaceMethod(cls, selector, replacement, method_getTypeEncoding(method));
}

static void RSRDumpClass(Class cls) {
    if (!RSRDebug || !cls) {
        return;
    }
    unsigned int count = 0;
    Ivar *ivars = class_copyIvarList(cls, &count);
    NSMutableArray *names = [NSMutableArray array];
    for (unsigned int index = 0; index < count; index++) {
        [names addObject:[NSString stringWithFormat:@"%s@%td", ivar_getName(ivars[index]),
                                                    ivar_getOffset(ivars[index])]];
    }
    free(ivars);
    RSRLog(@"class %s ivars: %@", class_getName(cls), [names componentsJoinedByString:@" "]);
}

static BOOL RSRInstall(void) {
    RSRTabItem = objc_getClass(RSRTabItemClass);
    if (!RSRTabItem) {
        return NO;
    }
    RSRIndicator = objc_getClass(RSRIndicatorClass);
    RSRDot = objc_getClass(RSRDotClass);
    for (size_t index = 0; index < sizeof(RSRSidebar) / sizeof(RSRSidebar[0]); index++) {
        RSRSidebar[index] = objc_getClass(RSRSidebarClasses[index]);
    }
    RSRLog(@"install tabItem=%d indicator=%d dot=%d sidebar=%d/%d/%d", RSRTabItem != nil, RSRIndicator != nil,
           RSRDot != nil, RSRSidebar[0] != nil, RSRSidebar[1] != nil, RSRSidebar[2] != nil);
    RSRDumpClass(RSRTabItem);

    Ivar selected = class_getInstanceVariable(RSRTabItem, "isSelected");
    RSRSelectedOffset = selected ? ivar_getOffset(selected) : -1;
    RSRLog(@"isSelected offset=%td", RSRSelectedOffset);
    RSRTitleStates = [NSMutableDictionary dictionary];
    RSRUnseenTitles = [NSMutableSet set];
    RSRRows = [NSHashTable weakObjectsHashTable];
    RSRLastStates = [NSMapTable weakToStrongObjectsMapTable];
    RSRHookVoidMethod(RSRTabItem, @selector(layout));
    RSRHookVoidMethod(RSRTabItem, @selector(viewDidMoveToWindow));

    // Status views change without always laying out the row, so poll the few
    // rows that exist. Each pass only walks a handful of subviews per row.
    RSRTimer = [NSTimer timerWithTimeInterval:0.25
                                      repeats:YES
                                        block:^(NSTimer *timer) {
                                          RSRPaintAllRows();
                                          if (RSRDebug) {
                                              // touch ~/Library/Logs/RexStatusRows.dump to log every row's tree.
                                              NSString *request = [NSHomeDirectory()
                                                  stringByAppendingPathComponent:@"Library/Logs/RexStatusRows.dump"];
                                              if ([[NSFileManager defaultManager] removeItemAtPath:request error:nil]) {
                                                  RSRDumpRows();
                                              }
                                          }
                                        }];
    RSRTimer.tolerance = 0.1;
    [[NSRunLoop mainRunLoop] addTimer:RSRTimer forMode:NSRunLoopCommonModes];

    [[NSNotificationCenter defaultCenter] addObserverForName:NSUserDefaultsDidChangeNotification
                                                      object:nil
                                                       queue:[NSOperationQueue mainQueue]
                                                  usingBlock:^(NSNotification *note) {
                                                    RSRRefreshThemeColors();
                                                  }];
    return YES;
}

static void RSRInstallWhenReady(NSInteger attempt) {
    if (RSRInstall()) {
        return;
    }
    if (attempt < 40) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.25 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
          RSRInstallWhenReady(attempt + 1);
        });
    } else {
        RSRLog(@"TabItemView class not found; leaving Rex unchanged");
    }
}

__attribute__((constructor)) static void RSRInitialize(void) {
    @autoreleasepool {
        if (![[NSBundle mainBundle].bundleIdentifier isEqualToString:@"com.superlogical.rex"]) {
            return;
        }
        RSRDebug = getenv("REX_STATUS_ROWS_DEBUG") != NULL ||
                   [[NSUserDefaults standardUserDefaults] boolForKey:@"RexStatusRows.debug"];
        dispatch_async(dispatch_get_main_queue(), ^{
          RSRInstallWhenReady(0);
        });
    }
}
