import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('one click is "1 click"', () {
    const en = AppStrings(AppLocale.en);
    const bn = AppStrings(AppLocale.bn);
    expect(en.t('deal.clicks', <String, Object?>{'human': 1}), '1 click');
    expect(en.t('deal.clicks', <String, Object?>{'human': 0}), '0 clicks');
    expect(en.t('hire.w.leftDays', <String, Object?>{'n': 1}), '1 day left');
    expect(bn.t('deal.clicks', <String, Object?>{'human': 1}), '1 ক্লিক');
  });
}
