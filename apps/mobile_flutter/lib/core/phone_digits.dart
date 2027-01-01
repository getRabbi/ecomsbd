/// Bangla digits as ASCII; everything else as it is.
String asciiDigits(String typed) => typed.replaceAllMapped(
  RegExp('[০-৯]'),
  (match) => '${'০১২৩৪৫৬৭৮৯'.indexOf(match[0]!)}',
);

/// A Bangladeshi mobile number in any of the forms sellers type, Bangla digits
/// too. The API checks it again.
bool looksLikeBdMobile(String typed) => RegExp(
  r'^(?:\+?88)?01[3-9]\d{8}$',
).hasMatch(asciiDigits(typed).replaceAll(RegExp(r'[\s\-().]'), ''));
