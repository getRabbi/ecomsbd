import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/auth/login_rules.dart';
import '../../l10n/app_strings.dart';
import '../auth/email_auth_screen.dart';
import '../auth/login_parts.dart';
import '../creator_studio/creator_onboarding.dart';
import 'shop_setup_screen.dart';

/// Somebody is logged in and has no workspace yet: the question what they do,
/// then a shop (D25) or a creator's page (D26). The same as the web's.
class FirstStepsScreen extends ConsumerWidget {
  const FirstStepsScreen({required this.onComplete, super.key});

  final VoidCallback onComplete;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(authControllerProvider);
    final profile = state.profile;
    final controller = ref.read(authControllerProvider.notifier);
    final role = SignupRole.parse(profile?.signupIntent);
    void pick(SignupRole next) => controller.chooseRole(next);

    final open = profile?.marketCreatorSignup ?? false;
    // A shop that was made but not finished is finished, whoever asks; and
    // there is nothing to choose while creators cannot join.
    if (profile?.tenantId != null || !open || role == SignupRole.seller) {
      return ShopSetupScreen(
        onComplete: onComplete,
        onCreator: open && profile?.tenantId == null
            ? () => pick(SignupRole.creator)
            : null,
      );
    }
    final problem = state.error == null
        ? null
        : AuthProblem(error: state.error!);
    return AuthPage(
      title: context.tr(role == null ? 'setup.role' : 'signup.title'),
      line: role == null ? context.tr('setup.roleLine') : null,
      bare: role != null,
      children: [
        if (role == null)
          RoleCards(asked: false, onPick: state.isBusy ? null : pick)
        else
          CreatorOnboarding(
            onChanged: onComplete,
            onSeller: () => pick(SignupRole.seller),
          ),
        ?problem,
        const LogOutLine(),
      ],
    );
  }
}

/// Somebody in the wrong account gets out from the first page.
class LogOutLine extends ConsumerWidget {
  const LogOutLine({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => TextButton(
    onPressed: ref.watch(authControllerProvider).isBusy
        ? null
        : () => ref.read(authControllerProvider.notifier).signOut(),
    child: Text(context.tr('common.signOut')),
  );
}
