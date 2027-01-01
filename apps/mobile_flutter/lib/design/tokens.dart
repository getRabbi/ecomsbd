import 'package:flutter/material.dart';

/// Design tokens for the ecomsbd premium Reddit-glass UI.
///
/// Values are lifted directly from the locked HTML prototype's `:root` block so
/// the Flutter app and the reference render the same colours and shadows. The
/// only place this file deliberately departs from the prototype is the type
/// scale — see [EcomsbdType].
///
/// Nothing in the app hard-codes a colour, radius or shadow; components take
/// them from here so a palette change is one edit rather than an audit.
class EcomsbdColors {
  const EcomsbdColors._();

  // --- surfaces -------------------------------------------------------------
  /// `--bg`
  static const Color background = Color(0xFFF2F5F8);

  /// `--bg2`
  static const Color backgroundLight = Color(0xFFF8FAFC);

  /// Warm/cool wash behind the page, matching the prototype's body gradient.
  static const Color washOrange = Color(0x18FF4500);
  static const Color washBlue = Color(0x1A2C64D8);

  /// The final prototype's warm off-white page: peach in the top-left corner
  /// fading to a cool light grey (`body` gradient under `.app`).
  static const Color gradientTop = Color(0xFFFBF3EF);
  static const Color gradientMid = Color(0xFFF4F7F9);
  static const Color gradientBottom = Color(0xFFEEF3F8);

  // --- ink ------------------------------------------------------------------
  /// `--ink`
  static const Color ink = Color(0xFF11161D);

  /// `--muted`
  static const Color muted = Color(0xFF697481);

  /// `--muted2`
  static const Color muted2 = Color(0xFF99A3AD);

  // --- glass ----------------------------------------------------------------
  /// `--glass`
  static const Color glass = Color(0xABFFFFFF);

  /// `--glass-strong`
  static const Color glassStrong = Color(0xE0FFFFFF);

  /// `--glass-dark`
  static const Color glassDark = Color(0x8A0E1827);

  /// `--stroke`
  static const Color stroke = Color(0x13151F2B);

  /// `--whiteStroke`
  static const Color whiteStroke = Color(0xF5FFFFFF);

  // --- brand ----------------------------------------------------------------
  /// `--orange` — the Reddit-orange accent.
  static const Color orange = Color(0xFFFF4500);

  /// `--orange2`
  static const Color orangeLight = Color(0xFFFF7D52);

  /// `--orangeSoft`
  static const Color orangeSoft = Color(0x1CFF4500);

  /// Contact shadow under the animated brand mark. A deep warm brown rather
  /// than the neutral shadow ink: the shadow of an orange object reads warm.
  /// Its strength is set by the animation, not here.
  static const Color brandMarkShadow = Color(0xFF5A260E);

  // --- semantic -------------------------------------------------------------
  // Master spec section 122: state is never communicated by colour alone; every
  // component pairing these with a status also renders an icon or a label.
  static const Color green = Color(0xFF11814A);
  static const Color greenSoft = Color(0x1C11814A);
  static const Color red = Color(0xFFC73A40);
  static const Color redSoft = Color(0x1CC73A40);
  static const Color amber = Color(0xFF9D6400);
  static const Color amberSoft = Color(0x2EFFB835);
  static const Color blue = Color(0xFF2C64D8);
  static const Color blueSoft = Color(0x1C2C64D8);
  static const Color neutralSoft = Color(0x1A5A6672);
  static const Color neutralInk = Color(0xFF59636C);

  // --- hero navy ------------------------------------------------------------
  /// `--navy`, `--navy2`, `--navy3`
  static const Color navy = Color(0xFF07111E);
  static const Color navyMid = Color(0xFF0C2744);
  static const Color navyLight = Color(0xFF285781);
  static const Color navyHeroTop = Color(0xFF2C5E8D);
  static const Color navyHeroUpper = Color(0xFF12385F);
  static const Color navyHeroLower = Color(0xFF091D34);
  static const Color navyHeroBottom = Color(0xFF06111F);

  /// Highlight blooms inside the navy hero.
  static const Color heroGlowBlue = Color(0x7068ABFF);
  static const Color heroGlowOrange = Color(0x33FF4500);

  // Marketplace V2, as the web's `--studio*`, `--brand-*` and `--good-*`: a
  // creator's screens are purple with the same rules as the shop's orange.
  static const Color studio = Color(0xFF6544ED);
  static const Color studioSoft = Color(0xFFF0ECFF);
  static const Color studioInk = Color(0xFF4B30C2);
  static const Color brandSoft = Color(0xFFFFF1EC);
  static const Color brandInk = Color(0xFFB53100);
  static const Color goodSoft = Color(0xFFE7F4EC);
  static const Color goodInk = Color(0xFF0F6B3D);

  /// Quiet words that still keep 4.5:1 on white and on [cell].
  static const Color soft = Color(0xFF56616E);
  static const Color star = Color(0xFFE08A00);
  static const Color verified = Color(0xFF2F8BF5);

  // --- chart / bar tracks ---------------------------------------------------
  static const Color trackLight = Color(0xFFE7ECF0);
  static const Color trackMuted = Color(0xFFE5EBEF);
  static const Color gridline = Color(0xFFDFE5EA);
  static const Color chartLabel = Color(0xFF8D98A2);
  static const Color donutRemainder = Color(0xFFDCE2E7);
  static const Color barComparisonBase = Color(0xFFD7E1EA);
  static const Color rowIconBackground = Color(0xFFEAF0F4);
  static const Color rowIconInk = Color(0xFF53616E);
  static const Color miniTile = Color(0xFFF3F6F8);
  static const Color tagBackground = Color(0xFFEDF1F4);
  static const Color tagInk = Color(0xFF596570);

  // --- final prototype surfaces --------------------------------------------
  /// `--line` — the hairline border on every flat white card.
  static const Color line = Color(0xFFE6EBF0);

  /// Divider between rows inside a `.list-card`.
  static const Color lineSoft = Color(0xFFEDF0F3);

  /// `--peach` — the soft orange behind a row or quick-action icon.
  static const Color peach = Color(0xFFFFF0EA);

  /// `.cell`, `.money-tile` — the grey inset tile inside a white card.
  static const Color cell = Color(0xFFF6F8FA);

  /// `.btn.secondary`
  static const Color buttonSecondary = Color(0xFFF1F3F6);

  /// `.eyebrow`, `.group-title` and `.cell small`.
  static const Color eyebrowInk = Color(0xFF98A5B3);

  /// `.nav-btn` when not selected.
  static const Color navInactive = Color(0xFF6F7C8A);

  /// `.hero` — the Home summary card: deep navy into blue.
  static const List<Color> heroGradient = <Color>[
    Color(0xFF0F1D2E),
    Color(0xFF153B61),
    Color(0xFF2F69D9),
  ];

  /// `.daily-card` — the dark suggestions card.
  static const List<Color> dailyGradient = <Color>[
    Color(0xFF101C2B),
    Color(0xFF142D48),
    Color(0xFF1B4770),
  ];

  /// Secondary text on the dark hero and suggestions cards.
  static const Color onDarkMuted = Color(0xFFC7D3DF);
  static const Color onDarkFaint = Color(0xFF9CA9B7);

  /// `.saving-card` — the warm courier-saving preview.
  static const Color savingBorder = Color(0xFFFFE0D3);
  static const Color savingDivider = Color(0xFFF6E7E0);
  static const Color savingIcon = Color(0xFFFFEADF);

  /// `.alert-strip.bad`
  static const Color alertBadFill = Color(0xFFFFF5F5);
  static const Color alertBadBorder = Color(0xFFFFD7D7);
  static const Color alertBadIcon = Color(0xFFFFE5E5);

  /// `.detect-card` — the dashed order-from-chat panel.
  static const Color detectBorder = Color(0xFFFFB794);
  static const Color detectFill = Color(0xFFFFF9F5);
  static const Color detectInk = Color(0xFFC84A11);
  static const Color detectCellBorder = Color(0xFFF3E3DC);
}

/// Corner radii. `--r-xl` … `--r-sm`.
class EcomsbdRadii {
  const EcomsbdRadii._();

  static const double xl = 30;
  static const double lg = 22;
  static const double md = 18;
  static const double sm = 13;
  static const double pill = 999;

  static const BorderRadius cardLarge = BorderRadius.all(Radius.circular(lg));
  static const BorderRadius cardMedium = BorderRadius.all(Radius.circular(md));
  static const BorderRadius cardSmall = BorderRadius.all(Radius.circular(sm));

  /// `.list-card`, `.order`, `.progress-card` — the flat white card.
  static const BorderRadius card = BorderRadius.all(Radius.circular(20));

  /// `.attention-item`, `.alert-strip`, `.spend-row`.
  static const BorderRadius row = BorderRadius.all(Radius.circular(16));
  static const BorderRadius round = BorderRadius.all(Radius.circular(pill));
}

/// Spacing scale. The prototype uses a tight 8–14px rhythm; these are the
/// values that actually recur in it.
class EcomsbdSpacing {
  const EcomsbdSpacing._();

  static const double xxs = 4;
  static const double xs = 6;
  static const double sm = 9;
  static const double md = 13;
  static const double lg = 17;
  static const double xl = 22;
  static const double xxl = 30;

  /// Horizontal page padding, matching `.page-body`.
  static const double page = 13;

  /// Clearance for the floating bottom navigation so content is never covered.
  static const double bottomNavClearance = 112;
}

/// Elevation. `--shadow` and `--shadow-soft`.
class EcomsbdShadows {
  const EcomsbdShadows._();

  static const List<BoxShadow> strong = <BoxShadow>[
    BoxShadow(color: Color(0x1C0F1823), blurRadius: 54, offset: Offset(0, 18)),
    BoxShadow(color: Color(0x0A0F1823), blurRadius: 12, offset: Offset(0, 3)),
  ];

  /// `.card` — restrained; flat cards carry only their hairline border.
  static const List<BoxShadow> card = <BoxShadow>[
    BoxShadow(color: Color(0x0A172337), blurRadius: 18, offset: Offset(0, 6)),
  ];

  /// `.hero` and `.daily-card`.
  static const List<BoxShadow> hero = <BoxShadow>[
    BoxShadow(color: Color(0x380F2A47), blurRadius: 36, offset: Offset(0, 14)),
  ];

  static const List<BoxShadow> soft = <BoxShadow>[
    BoxShadow(color: Color(0x120F1823), blurRadius: 28, offset: Offset(0, 8)),
  ];

  static const List<BoxShadow> pill = <BoxShadow>[
    BoxShadow(color: Color(0x1A141D28), blurRadius: 30, offset: Offset(0, 10)),
  ];

  static const List<BoxShadow> bottomNav = <BoxShadow>[
    BoxShadow(color: Color(0x2B121A24), blurRadius: 52, offset: Offset(0, 18)),
  ];
}

/// Typography.
///
/// This is the one place the implementation deliberately departs from the
/// prototype. The HTML is a desktop mock whose body copy sits at 8–10 CSS px;
/// rendered on a real 360dp Android screen those sizes are below the minimum
/// legible size and would fail master spec sections 52 and 124 ("large tap
/// targets", "scalable text"). The *hierarchy* is preserved exactly — hero
/// money dominates, section titles read as titles, supporting copy recedes —
/// while every size is lifted to a readable floor.
///
/// Recorded as an ADR: docs/ADR/0003-type-scale.md.
class EcomsbdType {
  const EcomsbdType._();

  static const String family = 'RedditSans';

  /// Reddit Sans has no Bengali coverage; Bangla copy falls through to Noto.
  static const List<String> fallback = <String>['NotoSansBengali'];

  static const TextStyle heroMoney = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 36,
    height: 1.0,
    fontWeight: FontWeight.w800,
    letterSpacing: -1.5,
    fontFeatures: <FontFeature>[FontFeature.tabularFigures()],
  );

  static const TextStyle heroTitle = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 28,
    height: 1.1,
    fontWeight: FontWeight.w800,
    letterSpacing: -0.9,
  );

  static const TextStyle pageTitle = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 25,
    height: 1.15,
    fontWeight: FontWeight.w800,
    letterSpacing: -0.7,
  );

  /// `h1` — a tab's screen title in the final prototype.
  static const TextStyle screenTitle = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 31,
    height: 1.08,
    fontWeight: FontWeight.w800,
    letterSpacing: -1.0,
  );

  /// `.section-head h2`.
  static const TextStyle sectionHead = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 19,
    height: 1.2,
    fontWeight: FontWeight.w800,
    letterSpacing: -0.4,
  );

  /// `.eyebrow` / `.group-title` — wide-tracked uppercase context line.
  static const TextStyle eyebrowWide = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 11,
    height: 1.25,
    fontWeight: FontWeight.w800,
    letterSpacing: 1.4,
  );

  static const TextStyle sectionTitle = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 16,
    height: 1.25,
    fontWeight: FontWeight.w700,
    letterSpacing: -0.2,
  );

  static const TextStyle metricValue = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 19,
    height: 1.15,
    fontWeight: FontWeight.w800,
    fontFeatures: <FontFeature>[FontFeature.tabularFigures()],
  );

  static const TextStyle bodyStrong = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 14,
    height: 1.3,
    fontWeight: FontWeight.w700,
  );

  static const TextStyle body = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 13,
    height: 1.45,
    fontWeight: FontWeight.w400,
  );

  static const TextStyle label = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 12,
    height: 1.35,
    fontWeight: FontWeight.w600,
  );

  static const TextStyle caption = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 11.5,
    height: 1.4,
    fontWeight: FontWeight.w400,
  );

  /// Uppercase micro-labels (`.eyebrow`, `.kpi small`). Used sparingly and
  /// always paired with a larger value beneath, so the small size carries no
  /// information on its own.
  static const TextStyle eyebrow = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 10,
    height: 1.2,
    fontWeight: FontWeight.w800,
    letterSpacing: 1.1,
  );

  /// Chips and badges.
  static const TextStyle chip = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 11.5,
    height: 1.1,
    fontWeight: FontWeight.w700,
  );

  /// Money always renders with tabular figures so columns of amounts align.
  static const TextStyle money = TextStyle(
    fontFamily: family,
    fontFamilyFallback: fallback,
    fontSize: 14,
    height: 1.2,
    fontWeight: FontWeight.w700,
    fontFeatures: <FontFeature>[FontFeature.tabularFigures()],
  );
}

final RegExp _bangla = RegExp('[\u0980-\u09FF]');

/// Wide letter-spacing suits uppercase Latin labels. Bangla is shaped from
/// conjuncts that tracking pulls apart, so a Bangla label drops it.
TextStyle trackedFor(String text, TextStyle style) =>
    _bangla.hasMatch(text) ? style.copyWith(letterSpacing: 0) : style;

/// Minimum interactive sizes (master spec section 124).
class EcomsbdTouch {
  const EcomsbdTouch._();

  /// Android's minimum recommended touch target.
  static const double minTarget = 48;

  /// Height of the floating bottom navigation bar.
  static const double bottomNavHeight = 74;
}

/// Page-level layout metrics.
///
/// The floating top bar is painted in an overlay rather than in the layout
/// flow (see `EcomsbdScaffold`), so a scrolling page has to reserve its height
/// itself. Screens each reserved `viewPadding.top + minTarget + lg`, which is
/// 22dp short of the bar's real height and left every page title tucked under
/// the glass. The measurement lives here now, so one value moves them all.
class EcomsbdLayout {
  const EcomsbdLayout._();

  /// Height of `GlassTopBar`: a 48dp pill plus its 9/13 vertical padding.
  static const double topBarHeight =
      EcomsbdTouch.minTarget + EcomsbdSpacing.sm + EcomsbdSpacing.md;

  /// Breathing room between the top bar and the first line of a page.
  static const double headerGap = EcomsbdSpacing.lg;

  /// Top padding for a shell tab, whose content scrolls under the top bar.
  static double shellTopPadding(BuildContext context) =>
      MediaQuery.viewPaddingOf(context).top + topBarHeight + headerGap;

  /// Where a shell tab's pull-to-refresh spinner belongs: clear of the bar,
  /// not behind it.
  static double shellRefreshOffset(BuildContext context) =>
      MediaQuery.viewPaddingOf(context).top + topBarHeight;

  /// Top padding for a pushed screen, which sits inside a `SafeArea` and
  /// carries its own back control rather than the floating bar.
  static const double pushedTopPadding = EcomsbdSpacing.md;

  /// A pushed screen's refresh spinner, clear of its in-scroll header row.
  static const double pushedRefreshOffset = EcomsbdSpacing.sm;
}
