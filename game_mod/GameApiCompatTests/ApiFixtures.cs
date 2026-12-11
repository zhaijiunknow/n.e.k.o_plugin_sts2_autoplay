// Minimal game API fixtures: compile both with and without the removed members/types.
namespace MegaCrit.Sts2.Core.Entities.FoolArrows
{
    public enum ArrowStatus { Retrieved, Away,
#if LEGACY_API
        Destroyed,
#endif
    }
    public class ArrowSlot
    {
#if LEGACY_API
        public bool DestroyAfterImpaled { get; set; }
#endif
    }
}
namespace MegaCrit.Sts2.Core.Models
{
    public class AbstractModel;
    public class PowerModel : AbstractModel;
    public class CardModel : AbstractModel
    {
        public int UpgradeCount { get; private set; }
        public bool Silent { get; private set; }
#if LEGACY_API
        public void UpgradeInternal() { UpgradeCount++; }
#else
        public void UpgradeInternal(bool silent = false) { UpgradeCount++; Silent = silent; }
#endif
    }
}
namespace MegaCrit.Sts2.Core.Models.Powers
{
    public class FreeAttackPower : PowerModel;
#if LEGACY_API
    public class FreeCardPower : PowerModel;
#endif
}
namespace MegaCrit.Sts2.Core.Entities.Cards
{
    public enum CardTag { Wah, Cho, Ki, Shoot }
    public class Card { public HashSet<CardTag> Tags { get; } = []; }
    public class CardPlay
    {
        public required Players.Player Player { get; init; }
        public Card Card { get; } = new();
    }
}
namespace MegaCrit.Sts2.Core.Entities.Players
{
    public class Player { public PlayerCreature Creature { get; } = new(); }
    public class PlayerCreature { public CombatState CombatState { get; } = new(); }
    public class CombatState { public int Turn { get; set; } = 2; }
}
namespace MegaCrit.Sts2.Core.Combat
{
    public class CombatManager
    {
        public static CombatManager Instance { get; } = new();
        public History History { get; } = new();
    }
    public class History
    {
        public List<Entry> CardPlaysFinished { get; } = [];
        public List<Entry> CardPlaysStarted { get; } = [];
    }
    public class Entry
    {
        public required Entities.Cards.CardPlay CardPlay { get; init; }
        public int Turn { get; init; } = 2;
        public bool HappenedThisTurn(Entities.Players.CombatState state) => Turn == state.Turn;
    }
}

// Signature fixtures intentionally expose only one generation of the APIs per build.
namespace MegaCrit.Sts2.Core.Entities.Creatures
{
    public class Creature;
    public enum DamagePreviewTiming { None, Immediate, Poison }
}
namespace MegaCrit.Sts2.Core.Runs { public interface IRunState; public class RunState : IRunState; }
namespace MegaCrit.Sts2.Core.Combat { public interface ICombatState; }
namespace MegaCrit.Sts2.Core.ValueProps { public enum ValueProp { Move } }
namespace MegaCrit.Sts2.Core.Hooks
{
    using Entities.Creatures;
    using Models;
    public enum HpLossHookPhase { All, BeforeOsty }
    public static class Hook
    {
        public static int Calls;
        public static DamagePreviewTiming? Timing;
        public static HpLossHookPhase Phase;
        public static object?[] Arguments = [];
        public static readonly AbstractModel Modifier = new();
        public static decimal ModifyHpLost(Runs.IRunState run, Combat.ICombatState? combat,
            Creature target, decimal amount, ValueProps.ValueProp props, Creature? dealer, CardModel? card,
#if !LEGACY_API
            DamagePreviewTiming timing,
#endif
            HpLossHookPhase phase, out IEnumerable<AbstractModel> modifiers)
        {
            Calls++;
#if !LEGACY_API
            Timing = timing;
#endif
            Phase = phase;
            Arguments = [run, combat, target, props, dealer, card];
            modifiers = [Modifier];
            return amount / 2;
        }
    }
}
namespace MegaCrit.Sts2.Core.Commands
{
    using Entities.Players;
    public static class MelodyCmd
    {
        public static Dictionary<Player, HashSet<Entities.Cards.CardTag>> Held = new();
        private static bool Has(Player p, Entities.Cards.CardTag t) => Held.TryGetValue(p, out var h) && h.Contains(t);
#if LEGACY_API
        public static bool PlayedWahThisTurn(Player p) => Has(p, Entities.Cards.CardTag.Wah);
        public static bool PlayedChoThisTurn(Player p) => Has(p, Entities.Cards.CardTag.Cho);
        public static bool PlayedKiThisTurn(Player p) => Has(p, Entities.Cards.CardTag.Ki);
        public static int MelodiesThisTurn(Player p) => Held.TryGetValue(p, out var h) ? h.Count : 0;
#else
        public static bool HasWahMelody(Player p) => Has(p, Entities.Cards.CardTag.Wah);
        public static bool HasChoMelody(Player p) => Has(p, Entities.Cards.CardTag.Cho);
        public static bool HasKiMelody(Player p) => Has(p, Entities.Cards.CardTag.Ki);
        public static int MelodyCount(Player p) => Held.TryGetValue(p, out var h) ? h.Count : 0;
#endif
    }
}
