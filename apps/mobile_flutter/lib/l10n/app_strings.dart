import 'package:flutter/foundation.dart' show SynchronousFuture;
import 'package:flutter/widgets.dart';

import 'app_locale.dart';
import 'app_strings_data.dart';
import 'seller_final_strings.dart';

/// Seller-facing copy in the selected language.
///
/// One catalogue, two languages, shared keys — deliberately not two screen
/// trees. A key that exists in only one language falls back to English rather
/// than rendering blank, and in debug an unknown key trips an assert so a typo
/// is found while building the screen rather than by a seller.
///
/// What is *not* in here, on purpose: API values, enum and database keys, log
/// lines, developer text, courier and provider brand names, and technical
/// identifiers. Those are contract, not copy, and translating them would break
/// the thing they identify.
@immutable
class AppStrings {
  const AppStrings(this.locale);

  final AppLocale locale;

  static const LocalizationsDelegate<AppStrings> delegate =
      _AppStringsDelegate();

  /// The catalogue for the language in force at this point in the tree.
  ///
  /// Falls back to Bangla rather than throwing if used above the delegate,
  /// which only happens in a widget test that forgot it.
  static AppStrings of(BuildContext context) =>
      Localizations.of<AppStrings>(context, AppStrings) ??
      const AppStrings(AppLocale.bn);

  /// Look up [key], substituting `{name}` placeholders from [vars].
  String t(String key, [Map<String, Object?>? vars]) {
    final table = locale == AppLocale.en ? englishStrings : banglaStrings;
    final own = !readsAsShop
        ? null
        : locale == AppLocale.en
        ? shopWordsEn[key]
        : shopWordsBn[key];
    var value = own ?? table[key] ?? englishStrings[key];
    assert(value != null, 'Missing translation for "$key"');
    value ??= key;
    if (vars != null && vars.isNotEmpty) {
      // `{n|click|clicks}`: the first word when `n` is 1, as on the web.
      value = value.replaceAllMapped(
        _counted,
        (match) => '${vars[match[1]]}' == '1' ? match[2]! : match[3]!,
      );
      for (final entry in vars.entries) {
        value = value!.replaceAll('{${entry.key}}', '${entry.value ?? ''}');
      }
    }
    return value!;
  }

  /// The membership role as the seller reads it.
  ///
  /// Falls back to the raw API value, so a role added on the server renders
  /// as-is instead of tripping the missing-key assert.
  String role(String raw) {
    final key = 'role.${raw.toLowerCase()}';
    return englishStrings.containsKey(key) ? t(key) : raw;
  }

  /// Count-aware lookup: `<key>.one` when [count] is 1, else `<key>.other`.
  ///
  /// Bangla does not inflect these the way English does, so both forms usually
  /// carry the same wording there; the split exists so the English side reads
  /// correctly rather than as "1 orders".
  String plural(String key, int count, [Map<String, Object?>? vars]) => t(
    '$key.${count == 1 ? 'one' : 'other'}',
    <String, Object?>{'count': count, ...?vars},
  );
}

/// Whether the open workspace is a shop. A shop has its own words for what the Studio calls a
/// deal, a listing, a hire or a statement: product, job, payment ([shopWordsEn]). The shell
/// sets it with every workspace; like [activeAppLocale] it is also read without a context.
bool readsAsShop = false;

final RegExp _counted = RegExp(r'\{(\w+)\|([^|{}]*)\|([^|{}]*)\}');

class _AppStringsDelegate extends LocalizationsDelegate<AppStrings> {
  const _AppStringsDelegate();

  @override
  bool isSupported(Locale locale) =>
      locale.languageCode == 'bn' || locale.languageCode == 'en';

  @override
  Future<AppStrings> load(Locale locale) => SynchronousFuture<AppStrings>(
    AppStrings(AppLocale.fromCode(locale.languageCode)),
  );

  @override
  bool shouldReload(_AppStringsDelegate old) => false;
}

/// `context.tr('orders.title')` at every call site.
extension AppStringsContext on BuildContext {
  AppStrings get strings => AppStrings.of(this);

  String tr(String key, [Map<String, Object?>? vars]) =>
      AppStrings.of(this).t(key, vars);

  String trPlural(String key, int count, [Map<String, Object?>? vars]) =>
      AppStrings.of(this).plural(key, count, vars);
}
