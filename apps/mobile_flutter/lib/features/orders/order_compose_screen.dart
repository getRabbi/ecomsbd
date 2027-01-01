import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../core/cod.dart';
import '../../core/money.dart';
import '../../data/commerce/commerce_providers.dart';
import '../../data/commerce/models.dart';
import '../../data/commerce/orders_repository.dart';
import '../../design/components/badges.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../l10n/chat_order_strings.dart' show parseNoteKey;
import '../shared/data_state.dart';
import '../shared/inputs.dart';
import '../../data/chat_orders/chat_orders.dart';
import 'duplicate_warning_sheet.dart';
import 'product_picker_sheet.dart';

/// A line the seller is composing.
class _DraftItem {
  _DraftItem({String? name, int quantity = 1, int unitPricePaisa = 0})
    : name = TextEditingController(text: name ?? ''),
      quantity = TextEditingController(text: '$quantity'),
      price = TextEditingController(
        text: unitPricePaisa == 0 ? '' : _taka(unitPricePaisa),
      );

  final TextEditingController name;
  final TextEditingController quantity;
  final TextEditingController price;

  String? productId;

  /// The catalogue product's name, when one is chosen.
  String? productName;
  String? variantId;
  String? variantName;

  /// The product has sizes or colours and none is chosen yet.
  bool needsVariant = false;

  /// What the chat parser found for this line, when it came from a chat.
  ChatDraftMatch? match;

  /// A chat line the parser could not pin to one product: the seller must
  /// choose before saving.
  bool get needsProduct => match?.status == 'AMBIGUOUS' && productId == null;

  static String _taka(int paisa) =>
      (paisa / 100).toStringAsFixed(paisa % 100 == 0 ? 0 : 2);

  void dispose() {
    name.dispose();
    quantity.dispose();
    price.dispose();
  }
}

/// Create an order — typed in, or pasted from Messenger.
///
/// Both routes end at the same review form, because the parser's output is a
/// *suggestion*: master spec section 7.1 requires the seller to confirm and
/// edit every field before anything is saved, and a field the parser was unsure
/// about arrives empty rather than guessed.
///
/// Saving creates the order and stops. No courier is contacted — booking is an
/// explicit, separate action, because an external create is irreversible
/// (section 62.17).
class OrderComposeScreen extends ConsumerStatefulWidget {
  const OrderComposeScreen({
    super.key,
    this.startWithPaste = false,
    this.initialParsed,
    this.chatDraft,
  });

  /// Open straight on the paste tab.
  final bool startWithPaste;

  /// A message already parsed elsewhere (the Inbox), opened straight on the
  /// review form so the seller checks every field before saving.
  final ParsedOrder? initialParsed;

  /// A draft read from Messenger or WhatsApp. Saving confirms it on the
  /// server, which creates the order exactly once however often it is sent.
  final ChatDraft? chatDraft;

  @override
  ConsumerState<OrderComposeScreen> createState() => _OrderComposeScreenState();
}

class _OrderComposeScreenState extends ConsumerState<OrderComposeScreen> {
  final GlobalKey<FormState> _form = GlobalKey<FormState>();

  final TextEditingController _paste = TextEditingController();
  final TextEditingController _phone = TextEditingController();
  final TextEditingController _name = TextEditingController();
  final TextEditingController _address = TextEditingController();
  final TextEditingController _district = TextEditingController();
  final TextEditingController _area = TextEditingController();
  final TextEditingController _cod = TextEditingController();
  final TextEditingController _delivery = TextEditingController();
  final TextEditingController _note = TextEditingController();
  // V5 WP-M3.1: a creator's promo code (only where the market is on).
  final TextEditingController _creatorCode = TextEditingController();

  List<_DraftItem> _items = <_DraftItem>[_DraftItem()];

  /// True while the seller is on the paste step.
  late bool _pasting = widget.startWithPaste;

  bool _parsing = false;
  bool _saving = false;
  ApiError? _error;
  ParsedOrder? _parsed;
  Customer? _knownCustomer;

  /// Fields the parser was unsure about, marked for the seller to check.
  Set<String> _uncertain = <String>{};

  String? _sourceText;

  /// The seller typed the COD (spec WP0.4). Otherwise the field stays blank
  /// and COD is the order total, recomputed on every change.
  bool _codByHand = false;

  /// The message's payment amounts leave a doubt, and the seller has not said
  /// yes to the COD yet.
  bool _codToConfirm = false;

  @override
  void initState() {
    super.initState();
    final draft = widget.chatDraft;
    if (draft != null) {
      _creatorCode.text = draft.creatorCode ?? '';
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        _applyChat(draft);
        unawaited(_lookupCustomer());
      });
      return;
    }
    final parsed = widget.initialParsed;
    if (parsed != null) {
      _paste.text = parsed.sourceText;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        _applyParsed(parsed);
        unawaited(_lookupCustomer());
      });
    }
  }

  @override
  void dispose() {
    _paste.dispose();
    _phone.dispose();
    _name.dispose();
    _address.dispose();
    _district.dispose();
    _area.dispose();
    _cod.dispose();
    _delivery.dispose();
    _note.dispose();
    _creatorCode.dispose();
    for (final item in _items) {
      item.dispose();
    }
    super.dispose();
  }

  int? _paisa(String raw) {
    final text = normalizeDigits(raw).replaceAll(',', '').trim();
    if (text.isEmpty) {
      return 0;
    }
    final match = RegExp(r'^(\d+)(?:\.(\d{1,2}))?$').firstMatch(text);
    if (match == null) {
      return null;
    }
    return int.parse(match.group(1)!) * 100 +
        int.parse((match.group(2) ?? '').padRight(2, '0'));
  }

  /// What the seller will collect.
  ///
  /// A blank COD field means "the order total" (items + delivery charge),
  /// which is exactly what the hint under it shows (spec WP0.4). Reading
  /// blank as ৳0 would send a zero-COD order for a parcel the courier is
  /// about to collect money for.
  int get _codAmount {
    if (!_codByHand || _cod.text.trim().isEmpty) {
      return _total;
    }
    return _paisa(_cod.text) ?? _total;
  }

  int get _total =>
      orderTotal(items: _subtotal, delivery: _paisa(_delivery.text) ?? 0);

  /// The total, or null while an item has no price to add up.
  int? get _pricedTotal {
    for (final item in _items) {
      if (item.name.text.trim().isEmpty) continue;
      if ((_paisa(item.price.text) ?? 0) <= 0) return null;
    }
    return _total;
  }

  /// A COD that came with the form (parsed, or a chat draft's): kept as the
  /// seller's own figure only when it is not the total it would follow.
  void _takeCod(int? cod) {
    _codByHand = codSetByHand(cod, _pricedTotal);
    _cod.text = _codByHand && cod != null ? _DraftItem._taka(cod) : '';
  }

  int get _subtotal {
    var total = 0;
    for (final item in _items) {
      final quantity =
          int.tryParse(normalizeDigits(item.quantity.text).trim()) ?? 0;
      total += (_paisa(item.price.text) ?? 0) * quantity;
    }
    return total;
  }

  // --- parsing --------------------------------------------------------------

  Future<void> _parse() async {
    final text = _paste.text.trim();
    if (text.isEmpty) {
      return;
    }
    setState(() {
      _parsing = true;
      _error = null;
    });

    try {
      final parsed = await ref.read(ordersRepositoryProvider).parse(text);
      if (!mounted) {
        return;
      }
      _applyParsed(parsed);
    } on ApiError catch (error) {
      if (mounted) {
        setState(() {
          _parsing = false;
          _error = error;
        });
      }
    }
  }

  void _applyParsed(ParsedOrder parsed) {
    for (final item in _items) {
      item.dispose();
    }

    setState(() {
      _parsing = false;
      _parsed = parsed;
      // Always kept, even on a total parse failure: the seller's original text
      // must never be the thing that gets lost.
      _sourceText = parsed.sourceText;
      _name.text = parsed.customerName ?? '';
      _phone.text = parsed.needsPhoneSelection
          ? ''
          : (parsed.selectedPhone ?? '');
      _address.text = parsed.address ?? '';
      _note.text = parsed.notes ?? '';
      _items = parsed.items.isEmpty
          ? <_DraftItem>[_DraftItem()]
          : <_DraftItem>[
              for (final item in parsed.items)
                _DraftItem(
                  name: item.displayName,
                  quantity: item.quantity,
                  unitPricePaisa: item.unitPricePaisa ?? 0,
                ),
            ];
      _uncertain = <String>{
        for (final field in <String>['name', 'phone', 'address', 'amount'])
          if (parsed.isUncertain(field)) field,
      };
      // The charge the message states is the order's delivery charge, not a product.
      if (parsed.deliveryFeePaisa != null) {
        _delivery.text = _DraftItem._taka(parsed.deliveryFeePaisa!);
      }
      // After the items: a chat amount equal to them follows the total.
      _takeCod(parsed.codAmountPaisa);
      _codToConfirm = parsed.confirmCod;
      _pasting = false;
    });
  }

  /// Fill the form from a chat draft: the parser's fields and, per line, the
  /// catalogue product it matched. Lines it could not match stay as written.
  void _applyChat(ChatDraft draft) {
    final parsed = draft.toParsed();
    _applyParsed(parsed);
    for (final item in _items) {
      item.dispose();
    }
    setState(() {
      _sourceText = null;
      _items = draft.items.isEmpty
          ? <_DraftItem>[_DraftItem()]
          : <_DraftItem>[
              for (final line in draft.items)
                _DraftItem(
                    name: line.match.isMatched
                        ? (line.match.productName ?? line.name)
                        : <String>[
                            line.name,
                            if (line.size != null) line.size!,
                          ].join(' '),
                    quantity: line.quantity,
                    unitPricePaisa: line.unitPricePaisa ?? 0,
                  )
                  ..match = line.match
                  ..productId = line.match.isMatched
                      ? line.match.productId
                      : null
                  ..productName = line.match.productName
                  ..variantId = line.match.variantId
                  ..variantName = line.match.variantName
                  ..needsVariant =
                      line.match.isMatched &&
                      line.match.variantStatus == 'AMBIGUOUS',
            ];
      _uncertain = <String>{
        for (final field in <String>['name', 'phone', 'address', 'amount'])
          if (draft.isUncertain(field) || draft.isMissing(field)) field,
      };
      // The zone charge inside a calculated COD is the delivery charge, so
      // the order's total and its COD agree.
      if (draft.deliveryFeePaisa != null) {
        _delivery.text = _DraftItem._taka(draft.deliveryFeePaisa!);
      }
      _takeCod(draft.codAmountPaisa);
    });
  }

  Future<void> _chooseProduct(_DraftItem item) async {
    final picked = await ProductPickerSheet.show(
      context,
      suggestions:
          item.match?.candidates ?? const <({String id, String name})>[],
      initialQuery: item.productId == null ? item.name.text.trim() : '',
      productId: item.needsVariant ? item.productId : null,
    );
    if (picked == null || !mounted) return;
    setState(() {
      item
        ..productId = picked.product.id
        ..productName = picked.product.name
        ..variantId = picked.variant?.id
        ..variantName = picked.variant?.name
        ..needsVariant = false;
      item.name.text = picked.product.name;
      if ((_paisa(item.price.text) ?? 0) == 0) {
        item.price.text = _DraftItem._taka(picked.product.sellingPrice.paisa);
      }
    });
  }

  Future<void> _lookupCustomer() async {
    final phone = _phone.text.trim();
    if (phone.length < 6) {
      return;
    }
    try {
      final customer = await ref
          .read(customersRepositoryProvider)
          .lookupByPhone(phone);
      if (mounted) {
        setState(() => _knownCustomer = customer);
      }
    } on ApiError {
      // A failed lookup is not worth interrupting order entry for; the server
      // resolves the customer again when the order is saved.
    }
  }

  // --- saving ---------------------------------------------------------------

  Future<void> _save() async {
    if (!(_form.currentState?.validate() ?? false)) {
      return;
    }
    final unresolved = _items.where(
      (item) =>
          item.name.text.trim().isNotEmpty &&
          (item.needsProduct || item.needsVariant),
    );
    if (unresolved.isNotEmpty) {
      setState(
        () => _error = const ApiError(
          code: ApiErrorCode.validation,
          messageBn: 'কাস্টমার কোন পণ্যটি চেয়েছেন তা বেছে নিন।',
          messageEn: 'Choose which product the customer meant.',
          retryable: false,
        ),
      );
      return;
    }
    if (_codToConfirm) {
      setState(
        () => _error = const ApiError(
          code: ApiErrorCode.validation,
          messageBn: 'কুরিয়ার কত টাকা নেবে তা দেখে টিক দিন।',
          messageEn: 'Check the COD and tick that it is right.',
          retryable: false,
        ),
      );
      return;
    }
    final items = <Map<String, dynamic>>[
      for (final item in _items)
        if (item.name.text.trim().isNotEmpty)
          <String, dynamic>{
            if (item.productId != null) 'product_id': item.productId,
            if (item.variantId != null) 'variant_id': item.variantId,
            'name': item.name.text.trim(),
            'quantity':
                int.tryParse(normalizeDigits(item.quantity.text).trim()) ?? 1,
            if ((_paisa(item.price.text) ?? 0) > 0)
              'unit_price_paisa': _paisa(item.price.text),
          },
    ];
    if (items.isEmpty) {
      setState(
        () => _error = const ApiError(
          code: ApiErrorCode.validation,
          messageBn: 'অন্তত একটি পণ্য যোগ করুন।',
          messageEn: 'Add at least one item.',
          retryable: false,
        ),
      );
      return;
    }

    setState(() {
      _saving = true;
      _error = null;
    });

    final repository = ref.read(ordersRepositoryProvider);

    // Ask before saving, so the warning arrives while the seller can still act
    // on it. This never blocks the save; it only offers the choice.
    try {
      final check = await repository.checkDuplicates(
        phone: _phone.text.trim(),
        codAmountPaisa: _codAmount,
        itemNames: <String>[for (final item in items) item['name'] as String],
      );
      if (check.possibleDuplicate && mounted) {
        final keep = await DuplicateWarningSheet.show(context, check);
        if (!keep) {
          if (mounted) {
            setState(() => _saving = false);
          }
          return;
        }
      }
    } on ApiError {
      // Offline, or the check failed. Creating the order is more important than
      // the warning, and the server checks again on create.
    }

    try {
      final draft = widget.chatDraft;
      final SavedOrder saved;
      if (draft != null) {
        // One request, one order: the server ties the order to the draft, so
        // a retry or a double tap returns the order it already made.
        final result = await ref
            .read(chatOrdersRepositoryProvider)
            .confirm(draft.id, <String, dynamic>{
              'phone': _phone.text.trim(),
              'items': items,
              if (_name.text.trim().isNotEmpty)
                'customer_name': _name.text.trim(),
              if (_address.text.trim().isNotEmpty)
                'address': _address.text.trim(),
              if (_district.text.trim().isNotEmpty)
                'district': _district.text.trim(),
              if (_area.text.trim().isNotEmpty) 'area': _area.text.trim(),
              'cod_amount_paisa': _codAmount,
              'delivery_fee_paisa': _paisa(_delivery.text) ?? 0,
              if (_note.text.trim().isNotEmpty) 'note': _note.text.trim(),
              if (_creatorCode.text.trim().isNotEmpty)
                'creator_code': _creatorCode.text.trim(),
            });
        saved = SavedOrder(
          order: result.order,
          isQueued: false,
          duplicateCheck: result.duplicateCheck,
        );
      } else {
        saved = await repository.create(
          phone: _phone.text.trim(),
          items: items,
          customerName: _name.text.trim(),
          address: _address.text.trim(),
          district: _district.text.trim(),
          area: _area.text.trim(),
          codAmountPaisa: _codAmount,
          deliveryFeePaisa: _paisa(_delivery.text) ?? 0,
          note: _note.text.trim(),
          sourceText: _sourceText,
          channel: _parsed == null ? 'MANUAL' : 'PASTE_PARSE',
          creatorCode: _creatorCode.text,
        );
      }
      if (mounted) {
        Navigator.of(context).pop(saved);
      }
    } on ApiError catch (error) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = error;
        });
      }
    }
  }

  // --- build ----------------------------------------------------------------

  /// V5 WP-M3.1: the shop has the market on and this member may tag a creator.
  bool get _market {
    // Signed-in app: the auth controller always exists. A screen pumped alone
    // (no session) simply has no creator code field.
    if (!ref.exists(authControllerProvider)) return false;
    final profile = ref.read(authControllerProvider).profile;
    return (profile?.marketAvailable ?? false) &&
        (profile?.can('market.tag') ?? false);
  }

  @override
  Widget build(BuildContext context) {
    return DetailScaffold(
      title: _pasting
          ? context.tr('oc.pasteTitle')
          : context.tr('orders.newOrder'),
      subtitle: _pasting ? context.tr('oc.pasteSub') : null,
      children: _pasting ? _pasteStep() : _reviewStep(),
    );
  }

  List<Widget> _pasteStep() {
    return <Widget>[
      GlassCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(context.tr('oc.pasteLabel'), style: EcomsbdType.bodyStrong),
            const SizedBox(height: 3),
            Text(
              context.tr('oc.pasteNote'),
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
            ),
            const SizedBox(height: EcomsbdSpacing.md),
            LabelledField(
              label: context.tr('oc.message'),
              controller: _paste,
              maxLines: 8,
              hint:
                  'Nusrat Jahan\n01712345678\nHouse 4, Road 2, Dhanmondi\n'
                  '1 Cotton Abaya XL\nCOD 1250',
            ),
          ],
        ),
      ),
      if (_error != null) ...<Widget>[
        const SizedBox(height: EcomsbdSpacing.sm),
        ErrorStateCard(error: _error!, onRetry: _parse),
      ],
      const SizedBox(height: EcomsbdSpacing.md),
      FilledButton(
        onPressed: _parsing ? null : _parse,
        style: FilledButton.styleFrom(
          backgroundColor: EcomsbdColors.orange,
          minimumSize: const Size.fromHeight(EcomsbdTouch.minTarget),
          shape: const StadiumBorder(),
          textStyle: EcomsbdType.label,
        ),
        child: Text(
          _parsing
              ? context.tr('common.reading')
              : context.tr('oc.readMessage'),
        ),
      ),
      const SizedBox(height: EcomsbdSpacing.sm),
      TextButton(
        onPressed: () => setState(() => _pasting = false),
        style: TextButton.styleFrom(
          minimumSize: const Size.fromHeight(EcomsbdTouch.minTarget),
          foregroundColor: EcomsbdColors.muted,
          textStyle: EcomsbdType.label,
        ),
        child: Text(context.tr('oc.typeInstead')),
      ),
    ];
  }

  List<Widget> _reviewStep() {
    final parsed = _parsed;

    return <Widget>[
      if (widget.chatDraft != null) ...<Widget>[
        _ChatSummary(draft: widget.chatDraft!),
        const SizedBox(height: EcomsbdSpacing.sm),
      ] else if (parsed != null) ...<Widget>[
        _ParseSummary(
          parsed: parsed,
          onEditText: () => setState(() => _pasting = true),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
      ],
      if (parsed != null && parsed.needsPhoneSelection) ...<Widget>[
        _PhoneChoice(
          phones: parsed.phones,
          selected: _phone.text,
          onSelected: (phone) {
            setState(() => _phone.text = phone);
            _lookupCustomer();
          },
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
      ],
      if (_error != null) ...<Widget>[
        ErrorStateCard(error: _error!),
        const SizedBox(height: EcomsbdSpacing.sm),
      ],
      Form(
        key: _form,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            GlassCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    context.tr('common.customer'),
                    style: EcomsbdType.bodyStrong,
                  ),
                  const SizedBox(height: EcomsbdSpacing.md),
                  _CheckThis(
                    show: _uncertain.contains('phone'),
                    child: LabelledField(
                      label: context.tr('common.phone'),
                      controller: _phone,
                      keyboardType: TextInputType.phone,
                      inputFormatters: <TextInputFormatter>[
                        FilteringTextInputFormatter.allow(
                          RegExp(r'[0-9০-৯+\- ]'),
                        ),
                      ],
                      onChanged: (_) => _knownCustomer == null
                          ? null
                          : setState(() => _knownCustomer = null),
                      validator: (value) =>
                          (value == null || value.trim().length < 6)
                          ? context.tr('oc.phoneRequired')
                          : null,
                    ),
                  ),
                  if (_knownCustomer != null) ...<Widget>[
                    const SizedBox(height: EcomsbdSpacing.xs),
                    _KnownCustomerNote(customer: _knownCustomer!),
                  ],
                  const SizedBox(height: EcomsbdSpacing.md),
                  _CheckThis(
                    show: _uncertain.contains('name'),
                    child: LabelledField(
                      label: context.tr('oc.name'),
                      controller: _name,
                      hint: context.tr('common.optional'),
                    ),
                  ),
                  const SizedBox(height: EcomsbdSpacing.md),
                  _CheckThis(
                    show: _uncertain.contains('address'),
                    child: LabelledField(
                      label: context.tr('oc.deliveryAddress'),
                      controller: _address,
                      maxLines: 3,
                    ),
                  ),
                  const SizedBox(height: EcomsbdSpacing.md),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: LabelledField(
                          label: context.tr('imp.colDistrict'),
                          controller: _district,
                          hint: context.tr('common.optional'),
                        ),
                      ),
                      const SizedBox(width: EcomsbdSpacing.sm),
                      Expanded(
                        child: LabelledField(
                          label: context.tr('imp.colArea'),
                          controller: _area,
                          hint: context.tr('common.optional'),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            GlassCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          context.tr('od.items'),
                          style: EcomsbdType.bodyStrong,
                        ),
                      ),
                      TextButton.icon(
                        onPressed: () =>
                            setState(() => _items.add(_DraftItem())),
                        icon: const Icon(Icons.add_rounded, size: 17),
                        label: Text(context.tr('oc.addItem')),
                        style: TextButton.styleFrom(
                          foregroundColor: EcomsbdColors.orange,
                          minimumSize: const Size(0, EcomsbdTouch.minTarget),
                          textStyle: EcomsbdType.chip,
                        ),
                      ),
                    ],
                  ),
                  for (var i = 0; i < _items.length; i++) ...<Widget>[
                    const SizedBox(height: EcomsbdSpacing.sm),
                    _ItemRow(
                      item: _items[i],
                      index: i,
                      canRemove: _items.length > 1,
                      onRemove: () => setState(() {
                        _items.removeAt(i).dispose();
                      }),
                      onChanged: () => setState(() {}),
                      onChooseProduct: () =>
                          unawaited(_chooseProduct(_items[i])),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            GlassCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    context.tr('money.title'),
                    style: EcomsbdType.bodyStrong,
                  ),
                  const SizedBox(height: EcomsbdSpacing.md),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: _CheckThis(
                          show: _uncertain.contains('amount'),
                          child: LabelledField(
                            label: context.tr('field.codToCollect'),
                            controller: _cod,
                            keyboardType: const TextInputType.numberWithOptions(
                              decimal: true,
                            ),
                            inputFormatters: <TextInputFormatter>[
                              FilteringTextInputFormatter.allow(
                                RegExp(r'[0-9০-৯.]'),
                              ),
                            ],
                            hint: _total == 0 ? null : Money(_total).format(),
                            onChanged: (value) => setState(
                              () => _codByHand = value.trim().isNotEmpty,
                            ),
                            validator: (value) => _paisa(value ?? '') == null
                                ? context.tr('oc.amountError')
                                : null,
                          ),
                        ),
                      ),
                      const SizedBox(width: EcomsbdSpacing.sm),
                      Expanded(
                        child: LabelledField(
                          label: context.tr('field.deliveryFee'),
                          controller: _delivery,
                          keyboardType: const TextInputType.numberWithOptions(
                            decimal: true,
                          ),
                          inputFormatters: <TextInputFormatter>[
                            FilteringTextInputFormatter.allow(
                              RegExp(r'[0-9০-৯.]'),
                            ),
                          ],
                          hint: context.tr('common.optional'),
                          onChanged: (_) => setState(() {}),
                        ),
                      ),
                    ],
                  ),
                  if (codDiffers(
                    byHand: _codByHand,
                    typed: _paisa(_cod.text),
                    total: _pricedTotal,
                  ))
                    Padding(
                      key: const ValueKey('oc.codDiffers'),
                      padding: const EdgeInsets.only(top: EcomsbdSpacing.sm),
                      child: Text(
                        context
                            .tr('oc.codDiffers')
                            .replaceAll(
                              '{cod}',
                              Money(_paisa(_cod.text) ?? 0).format(),
                            )
                            .replaceAll('{total}', Money(_total).format()),
                        style: EcomsbdType.caption.copyWith(
                          color: EcomsbdColors.amber,
                        ),
                      ),
                    ),
                  if (_parsed?.paidPaisa case final int paid)
                    Padding(
                      padding: const EdgeInsets.only(top: EcomsbdSpacing.sm),
                      child: Text(
                        context
                            .tr('oc.paidAlready')
                            .replaceAll('{paid}', Money(paid).format()),
                        key: const ValueKey('oc.paidAlready'),
                        style: EcomsbdType.caption,
                      ),
                    ),
                  if (_parsed?.confirmCod ?? false)
                    Material(
                      type: MaterialType.transparency,
                      child: CheckboxListTile(
                        key: const ValueKey('oc.confirmCod'),
                        contentPadding: EdgeInsets.zero,
                        controlAffinity: ListTileControlAffinity.leading,
                        value: !_codToConfirm,
                        onChanged: (yes) =>
                            setState(() => _codToConfirm = yes != true),
                        title: Text(
                          context
                              .tr('oc.confirmCod')
                              .replaceAll('{cod}', Money(_codAmount).format()),
                          style: EcomsbdType.body,
                        ),
                      ),
                    ),
                  const SizedBox(height: EcomsbdSpacing.md),
                  Row(
                    children: <Widget>[
                      Expanded(
                        child: Text(
                          context.tr('od.itemsTotal'),
                          style: EcomsbdType.caption.copyWith(
                            color: EcomsbdColors.muted,
                          ),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      const SizedBox(width: EcomsbdSpacing.xs),
                      MoneyText(
                        Money(_subtotal),
                        style: EcomsbdType.bodyStrong,
                      ),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            GlassCard(
              child: LabelledField(
                label: context.tr('common.note'),
                controller: _note,
                maxLines: 3,
                hint: context.tr('oc.noteHint'),
              ),
            ),
            if (_market) ...<Widget>[
              const SizedBox(height: EcomsbdSpacing.sm),
              GlassCard(
                child: LabelledField(
                  label: context.tr('oc.creatorCode'),
                  controller: _creatorCode,
                  hint: context.tr('oc.creatorCodeHint'),
                ),
              ),
            ],
            const SizedBox(height: EcomsbdSpacing.sm),
            const _NoCourierNote(),
            const SizedBox(height: EcomsbdSpacing.md),
            FilledButton(
              onPressed: _saving ? null : _save,
              style: FilledButton.styleFrom(
                backgroundColor: EcomsbdColors.orange,
                minimumSize: const Size.fromHeight(EcomsbdTouch.minTarget),
                shape: const StadiumBorder(),
                textStyle: EcomsbdType.label,
              ),
              child: Text(
                _saving
                    ? context.tr('common.saving')
                    : widget.chatDraft != null
                    ? context.tr('cho.confirmOrder')
                    : context.tr('oc.saveOrder'),
              ),
            ),
            if (parsed == null && widget.chatDraft == null) ...<Widget>[
              const SizedBox(height: EcomsbdSpacing.sm),
              TextButton.icon(
                onPressed: () => setState(() => _pasting = true),
                icon: const Icon(Icons.content_paste_rounded, size: 17),
                label: Text(context.tr('oc.pasteInstead')),
                style: TextButton.styleFrom(
                  minimumSize: const Size.fromHeight(EcomsbdTouch.minTarget),
                  foregroundColor: EcomsbdColors.muted,
                  textStyle: EcomsbdType.label,
                ),
              ),
            ],
          ],
        ),
      ),
    ];
  }
}

/// Where a chat draft came from, and that the seller confirms every field.
class _ChatSummary extends StatelessWidget {
  const _ChatSummary({required this.draft});

  final ChatDraft draft;

  @override
  Widget build(BuildContext context) {
    final channel = context.tr('cho.provider.${draft.provider}');
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              const Icon(
                Icons.forum_outlined,
                size: 18,
                color: EcomsbdColors.blue,
              ),
              const SizedBox(width: EcomsbdSpacing.sm),
              Expanded(
                child: Text(
                  context.tr('cho.reviewTitle', <String, Object?>{
                    'channel': channel,
                  }),
                  style: EcomsbdType.bodyStrong,
                ),
              ),
            ],
          ),
          const SizedBox(height: 3),
          Text(
            context.tr('cho.reviewNote'),
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
          if (draft.attachmentCount > 0) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.xs),
            Text(
              context.tr('cho.attachment', <String, Object?>{
                'channel': channel,
              }),
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.amber),
            ),
          ],
        ],
      ),
    );
  }
}

/// What the parser found, and what it could not.
class _ParseSummary extends StatelessWidget {
  const _ParseSummary({required this.parsed, required this.onEditText});

  final ParsedOrder parsed;
  final VoidCallback onEditText;

  @override
  Widget build(BuildContext context) {
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(
                parsed.isLowConfidence
                    ? Icons.help_outline_rounded
                    : Icons.auto_awesome_outlined,
                size: 18,
                color: parsed.isLowConfidence
                    ? EcomsbdColors.amber
                    : EcomsbdColors.blue,
              ),
              const SizedBox(width: EcomsbdSpacing.sm),
              Expanded(
                child: Text(
                  context.tr('oc.checkTitle'),
                  style: EcomsbdType.bodyStrong,
                ),
              ),
              TextButton(
                onPressed: onEditText,
                style: TextButton.styleFrom(
                  foregroundColor: EcomsbdColors.orange,
                  minimumSize: const Size(0, EcomsbdTouch.minTarget),
                  textStyle: EcomsbdType.chip,
                ),
                child: Text(context.tr('oc.editText')),
              ),
            ],
          ),
          const SizedBox(height: 3),
          Text(
            parsed.isLowConfidence
                ? context.tr('oc.lowConfidence')
                : context.tr('oc.fromMessage'),
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
          if (parsed.warnings.isNotEmpty) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.sm),
            for (final warning in parsed.warnings)
              Padding(
                padding: const EdgeInsets.only(bottom: 3),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    const Icon(
                      Icons.info_outline,
                      size: 14,
                      color: EcomsbdColors.amber,
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        // Launch run 19: the AI codes read in words.
                        warning.startsWith('AI_PARSE_')
                            ? context.tr('cho.warn.$warning')
                            : switch (parseNoteKey(warning)) {
                                final String key => context.tr(key),
                                null => warning,
                              },
                        style: EcomsbdType.caption.copyWith(
                          color: EcomsbdColors.amber,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ],
      ),
    );
  }
}

/// The parser found more than one number and will not choose.
class _PhoneChoice extends StatelessWidget {
  const _PhoneChoice({
    required this.phones,
    required this.selected,
    required this.onSelected,
  });

  final List<String> phones;
  final String selected;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            context.tr('oc.whichNumberTitle'),
            style: EcomsbdType.bodyStrong,
          ),
          const SizedBox(height: 3),
          Text(
            context.tr('oc.whichNumberBody'),
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
          const SizedBox(height: EcomsbdSpacing.sm),
          Wrap(
            spacing: EcomsbdSpacing.xs,
            runSpacing: EcomsbdSpacing.xs,
            children: <Widget>[
              for (final phone in phones)
                FilterToggle(
                  label: phone,
                  selected: selected == phone,
                  onChanged: (_) => onSelected(phone),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Marks a field the parser was not confident about.
class _CheckThis extends StatelessWidget {
  const _CheckThis({required this.show, required this.child});

  final bool show;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (!show) {
      return child;
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        child,
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: StatusChip(
            label: context.tr('imp.checkThis'),
            tone: Tone.warning,
            icon: Icons.edit_outlined,
          ),
        ),
      ],
    );
  }
}

class _KnownCustomerNote extends StatelessWidget {
  const _KnownCustomerNote({required this.customer});

  final Customer customer;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(EcomsbdSpacing.sm),
      decoration: BoxDecoration(
        color: customer.isBlocked ? Tone.bad.surface : Tone.info.surface,
        borderRadius: EcomsbdRadii.cardSmall,
      ),
      child: Row(
        children: <Widget>[
          Icon(
            customer.isBlocked ? Icons.block_rounded : Icons.history_rounded,
            size: 16,
            color: customer.isBlocked ? Tone.bad.ink : Tone.info.ink,
          ),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              customer.isBlocked
                  ? 'You blocked this customer. ${customer.flagReason ?? ''}'
                  : '${customer.displayName} · ${customer.orderCount} order'
                        '${customer.orderCount == 1 ? '' : 's'} · '
                        '${customer.successRateLabel}',
              style: EcomsbdType.caption.copyWith(
                color: customer.isBlocked ? Tone.bad.ink : Tone.info.ink,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// States plainly that saving does not book anything.
class _NoCourierNote extends StatelessWidget {
  const _NoCourierNote();

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const Icon(
          Icons.local_shipping_outlined,
          size: 15,
          color: EcomsbdColors.muted2,
        ),
        const SizedBox(width: 6),
        Expanded(
          child: Text(
            context.tr('oc.saveNote'),
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted2),
          ),
        ),
      ],
    );
  }
}

class _ItemRow extends StatelessWidget {
  const _ItemRow({
    required this.item,
    required this.index,
    required this.canRemove,
    required this.onRemove,
    required this.onChanged,
    required this.onChooseProduct,
  });

  final _DraftItem item;
  final int index;
  final bool canRemove;
  final VoidCallback onRemove;
  final VoidCallback onChanged;
  final VoidCallback onChooseProduct;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Row(
          children: <Widget>[
            Expanded(
              child: LabelledField(
                label: context.tr('oc.itemN', <String, Object?>{
                  'n': index + 1,
                }),
                controller: item.name,
                hint: 'Cotton Abaya XL',
              ),
            ),
            if (canRemove)
              IconButton(
                onPressed: onRemove,
                icon: const Icon(Icons.close_rounded, size: 18),
                tooltip: 'Remove item ${index + 1}',
                color: EcomsbdColors.muted,
              ),
          ],
        ),
        const SizedBox(height: EcomsbdSpacing.xs),
        Row(
          children: <Widget>[
            SizedBox(
              width: 92,
              child: LabelledField(
                label: context.tr('oc.qty'),
                controller: item.quantity,
                keyboardType: TextInputType.number,
                inputFormatters: <TextInputFormatter>[
                  FilteringTextInputFormatter.allow(RegExp(r'[0-9০-৯]')),
                ],
                onChanged: (_) => onChanged(),
              ),
            ),
            const SizedBox(width: EcomsbdSpacing.sm),
            Expanded(
              child: LabelledField(
                label: context.tr('field.unitPrice'),
                controller: item.price,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                inputFormatters: <TextInputFormatter>[
                  FilteringTextInputFormatter.allow(RegExp(r'[0-9০-৯.]')),
                ],
                onChanged: (_) => onChanged(),
              ),
            ),
          ],
        ),
        const SizedBox(height: EcomsbdSpacing.xs),
        _ProductLine(item: item, onChoose: onChooseProduct),
      ],
    );
  }
}

/// Which catalogue product a line is, or that the seller still has to say.
class _ProductLine extends StatelessWidget {
  const _ProductLine({required this.item, required this.onChoose});

  final _DraftItem item;
  final VoidCallback onChoose;

  @override
  Widget build(BuildContext context) {
    final String label;
    final Tone tone;
    if (item.needsProduct) {
      label = context.tr('cho.productAmbiguous');
      tone = Tone.warning;
    } else if (item.needsVariant) {
      label = context.tr('cho.variantNeeded', <String, Object?>{
        'product': item.productName ?? '',
      });
      tone = Tone.warning;
    } else if (item.productId != null) {
      label = <String>[
        item.productName ?? item.name.text,
        if (item.variantName != null) item.variantName!,
      ].join(' / ');
      tone = Tone.good;
    } else if (item.match?.status == 'NOT_FOUND') {
      label = context.tr('cho.productNotFound');
      tone = Tone.neutral;
    } else {
      label = context.tr('cho.customItem');
      tone = Tone.neutral;
    }
    return Row(
      children: <Widget>[
        Expanded(
          child: Align(
            alignment: Alignment.centerLeft,
            child: StatusChip(label: label, tone: tone, showIcon: false),
          ),
        ),
        TextButton(
          key: ValueKey('choose-product-${item.hashCode}'),
          onPressed: onChoose,
          style: TextButton.styleFrom(
            foregroundColor: EcomsbdColors.orange,
            minimumSize: const Size(0, EcomsbdTouch.minTarget),
            textStyle: EcomsbdType.chip,
          ),
          child: Text(
            item.productId == null
                ? context.tr('cho.choose')
                : context.tr('cho.change'),
          ),
        ),
      ],
    );
  }
}

/// Re-exported so the orders list can push this screen and read the result.
typedef ComposeResult = SavedOrder;
