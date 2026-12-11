using System.Reflection;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Commands;
using MegaCrit.Sts2.Core.Entities.Creatures;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Hooks;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Runs;
using MegaCrit.Sts2.Core.ValueProps;

namespace NekoComm.Game;

internal static partial class GameApiCompat
{
    private delegate decimal LegacyHpLoss(IRunState run, ICombatState? combat, Creature target,
        decimal amount, ValueProp props, Creature? dealer, CardModel? card, HpLossHookPhase phase,
        out IEnumerable<AbstractModel> modifiers);
    private delegate decimal TimedHpLoss(IRunState run, ICombatState? combat, Creature target,
        decimal amount, ValueProp props, Creature? dealer, CardModel? card, DamagePreviewTiming timing,
        HpLossHookPhase phase, out IEnumerable<AbstractModel> modifiers);

    private static readonly LegacyHpLoss HpLoss = BindHpLoss();

    // Observation computes HP loss as if the damage were executed now, matching its existing
    // non-preview ModifyDamage call. None preserves that contract (not a poison-turn preview).
    public static decimal ModifyHpLost(IRunState run, ICombatState? combat, Creature target,
        decimal amount, ValueProp props, Creature? dealer, CardModel? card, HpLossHookPhase phase,
        out IEnumerable<AbstractModel> modifiers) =>
        HpLoss(run, combat, target, amount, props, dealer, card, phase, out modifiers);

    private static LegacyHpLoss BindHpLoss()
    {
        Type[] legacy = [typeof(IRunState), typeof(ICombatState), typeof(Creature), typeof(decimal),
            typeof(ValueProp), typeof(Creature), typeof(CardModel), typeof(HpLossHookPhase),
            typeof(IEnumerable<AbstractModel>).MakeByRefType()];
        Type[] timed = [.. legacy.Take(7), typeof(DamagePreviewTiming), .. legacy.Skip(7)];
        var method = typeof(Hook).GetMethod("ModifyHpLost", BindingFlags.Public | BindingFlags.Static,
            null, timed, null);
        if (method != null)
        {
            var call = method.CreateDelegate<TimedHpLoss>();
            return (IRunState run, ICombatState? combat, Creature target, decimal amount, ValueProp props,
                Creature? dealer, CardModel? card, HpLossHookPhase phase, out IEnumerable<AbstractModel> modifiers) =>
                call(run, combat, target, amount, props, dealer, card, DamagePreviewTiming.None, phase, out modifiers);
        }
        method = typeof(Hook).GetMethod("ModifyHpLost", legacy)
            ?? throw new MissingMethodException(typeof(Hook).FullName, "ModifyHpLost");
        return method.CreateDelegate<LegacyHpLoss>();
    }

    // 0.115 may lose/reacquire melodies within a turn. Use the game's held-melody API,
    // not the historical number of cards played. Old offline engines retain their own API.
    private static readonly Func<Player, bool> Wah = BindMelody<bool>("HasWahMelody", "PlayedWahThisTurn");
    private static readonly Func<Player, bool> Cho = BindMelody<bool>("HasChoMelody", "PlayedChoThisTurn");
    private static readonly Func<Player, bool> Ki = BindMelody<bool>("HasKiMelody", "PlayedKiThisTurn");
    private static readonly Func<Player, int> Count = BindMelody<int>("MelodyCount", "MelodiesThisTurn");
    public static bool HasWahMelody(Player player) => Wah(player);
    public static bool HasChoMelody(Player player) => Cho(player);
    public static bool HasKiMelody(Player player) => Ki(player);
    public static int MelodyCount(Player player) => Count(player);

    private static Func<Player, T> BindMelody<T>(string current, string legacy) =>
        (typeof(MelodyCmd).GetMethod(current, [typeof(Player)])
            ?? typeof(MelodyCmd).GetMethod(legacy, [typeof(Player)])
            ?? throw new MissingMethodException(typeof(MelodyCmd).FullName, current))
        .CreateDelegate<Func<Player, T>>();
}
