using System.Text;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Entities.Ascension;
using MegaCrit.Sts2.Core.Models;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Runs;

namespace CombatSolver.HotKernel;

/// <summary>
/// Standalone immutable run-rules snapshot frozen with a combat root and shared across all HotKernel branches.
/// </summary>
internal sealed record HotCombatRulesSnapshot(
    GameMode GameMode,
    int AscensionLevel,
    ulong Ascensions,
    string? DominionId,
    bool HasMurderousModifier = false)
{
    /// <summary>
    /// Number of players in the combat. The kernel simulates the LOCAL player only; teammates are not
    /// simulated (their future actions are unknowable), but the player count changes enemy rules.
    /// </summary>
    public int PlayerCount { get; init; } = 1;

    /// <summary>
    /// STS2 0.113.1 <c>Creature.ScaleHpForMultiplayer</c>: HP of every monster created, hatched or revived
    /// mid-combat is multiplied by <c>playerCount * MultiplayerScalingModel.GetMultiplayerScaling</c>
    /// (1 in single-player). Frozen at the root because it depends on the encounter and the act.
    /// </summary>
    public decimal MultiplayerHpScale { get; init; } = 1m;

    /// <summary>
    /// STS2 0.113.1 <c>MultiplayerScalingModel.ModifyBlockMultiplicative</c>: powered monster-move block
    /// gained by an enemy is multiplied by <c>playerCount</c> (two players) or
    /// <c>playerCount * GetMultiplayerScaling</c> (three or more); 1 in single-player.
    /// </summary>
    public decimal MultiplayerEnemyBlockScale { get; init; } = 1m;

    public bool IsMultiplayer => PlayerCount > 1;

    public int ScaleMonsterHp(int hp)
        => MultiplayerHpScale == 1m ? hp : (int)Math.Min(hp * MultiplayerHpScale, 999_999_999m);

    public bool IsDread => GameMode == GameMode.Dread;
    public bool IsBlitz => GameMode == GameMode.Blitz;

    public bool HasAscension(AscensionLevel level)
        => (Ascensions & (1UL << (int)level)) != 0;

    public static HotCombatRulesSnapshot Capture(CombatState combat, bool hasMurderousModifier = false)
    {
        if (!NGame.IsMainThread())
            throw new InvalidOperationException("Capture live run rules on the main thread.");
        IRunState run = combat.RunState
            ?? throw new InvalidOperationException("Combat has no RunState.");
        HotCombatRulesSnapshot rules = Capture(run, combat.Dominion?.Id.Entry, hasMurderousModifier);
        int playerCount = combat.Players.Count;
        if (playerCount <= 1)
            return rules;
        decimal scaling = MultiplayerScalingModel.GetMultiplayerScaling(
            combat.Encounter, run.CurrentActIndex);
        return rules with
        {
            PlayerCount = playerCount,
            MultiplayerHpScale = playerCount * scaling,
            MultiplayerEnemyBlockScale = playerCount <= 2 ? playerCount : playerCount * scaling,
        };
    }

    internal static HotCombatRulesSnapshot Capture(IRunState run, string? dominionId, bool hasMurderousModifier = false)
    {
        if (!NGame.IsMainThread())
            throw new InvalidOperationException("Capture live run rules on the main thread.");
        AscensionManager ascensions = new(run.GameMode, run.AscensionLevel);
        ulong mask = 0;
        foreach (AscensionLevel level in Enum.GetValues<AscensionLevel>())
        {
            if (ascensions.HasLevel(level))
                mask |= 1UL << (int)level;
        }
        return new HotCombatRulesSnapshot(run.GameMode, run.AscensionLevel, mask, dominionId, hasMurderousModifier);
    }

    public bool Allows(CardModel card)
        => !IsBlitz || card.IsAllowedInBlitz;

    public void Append(StringBuilder text)
    {
        text.Append(";combat_rules=").Append((int)GameMode).Append(',')
            .Append(AscensionLevel).Append(',').Append(Ascensions).Append(',').Append(DominionId);
        if (HasMurderousModifier)
            text.Append(",murderous");
        // Keep the upstream single-player stamp; distinguish local co-op search roots.
        if (IsMultiplayer)
            text.Append(",players=").Append(PlayerCount);
    }
}
