/// The rules of login and sign-up without a screen, the same as the web's
/// (`apps/web/lib/login.ts`). Supabase decides who gets in; these decide what
/// a person is told.
library;

/// Supabase asks for 8 (`docs/email-templates/README.md`); the box counts down.
const int passwordMin = 8;
int passwordLeft(String value) =>
    value.length >= passwordMin ? 0 : passwordMin - value.length;

bool emailOk(String value) =>
    RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]{2,}$').hasMatch(value.trim());

/// The slips seen most. Fixed and short; it only ever asks.
const Map<String, String> _slips = <String, String>{
  'gmial.com': 'gmail.com',
  'gmai.com': 'gmail.com',
  'gmil.com': 'gmail.com',
  'gamil.com': 'gmail.com',
  'gnail.com': 'gmail.com',
  'gmail.co': 'gmail.com',
  'gmail.con': 'gmail.com',
  'yaho.com': 'yahoo.com',
  'yahoo.con': 'yahoo.com',
  'hotmial.com': 'hotmail.com',
  'outlok.com': 'outlook.com',
};

/// The address somebody probably meant, or null.
String? meantEmail(String value) {
  final address = value.trim();
  final at = address.lastIndexOf('@');
  if (at < 1) return null;
  final host = _slips[address.substring(at + 1).toLowerCase()];
  return host == null ? null : '${address.substring(0, at)}@$host';
}

/// How long to wait after too many tries: what Supabase said, else a minute.
int waitSeconds(String message) {
  final said = int.tryParse(
    RegExp(r'(\d+) second').firstMatch(message)?.group(1) ?? '',
  );
  return said != null && said > 0 && said <= 3600 ? said : 60;
}

/// Sign-up roles, as the API and the web's sign-up page name them.
enum SignupRole {
  seller,
  creator;

  static SignupRole? parse(Object? value) => switch ('$value'.toLowerCase()) {
    'seller' => SignupRole.seller,
    'creator' => SignupRole.creator,
    _ => null,
  };
}
