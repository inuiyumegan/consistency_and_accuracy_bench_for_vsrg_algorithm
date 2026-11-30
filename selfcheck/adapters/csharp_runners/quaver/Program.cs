// Quaver difficulty runner for CAB-VA.
//
// Computes Quaver's official mania (Keys) difficulty rating for a .osu beatmap.
// Quaver's native format is .qua, but Quaver.API ships an osu! importer
// (OsuBeatmap.ToQua), so charts can be fed in directly without pre-conversion.
//
// The rating is on Quaver's own scale (roughly 0-50 observed), NOT the dan/ND
// scale, so the harness must calibrate it (--scale non-nd).
//
// The processor identifies itself as version 0.0.5 -- an early, explicitly
// experimental build of Quaver's difficulty solver. Low scores here reflect the
// algorithm's maturity, not a fault in this adapter.
//
// Two modes (the persistent-server protocol mirrors the benchmark's spec):
//
//   1) One-shot:  dotnet quaver_runner.dll <beatmap.osu>
//        prints a single float on stdout
//
//   2) Server:    dotnet quaver_runner.dll --server
//        stdin lines:  {"id": 1, "file": "/abs/path/to/map.osu"}
//        stdout lines: {"id": 1, "difficulty": 12.34, "status": "ok"}
//                      {"id": 1, "difficulty": null, "status": "error", "error": "..."}

using System;
using System.Globalization;
using System.Text.Json;
using Quaver.API.Maps;
using Quaver.API.Maps.Parsers;

namespace CabQuaver
{
    internal static class Program
    {
        private static int Main(string[] args)
        {
            if (args.Length == 1 && args[0] == "--server")
                return RunServer();

            if (args.Length == 1)
            {
                Console.WriteLine(Calculate(args[0]).ToString("R", CultureInfo.InvariantCulture));
                return 0;
            }

            Console.Error.WriteLine("usage: dotnet quaver_runner.dll <beatmap.osu> | --server");
            return 2;
        }

        private static int RunServer()
        {
            string? line;
            while ((line = Console.In.ReadLine()) != null)
            {
                if (string.IsNullOrWhiteSpace(line))
                    continue;

                long id = -1;
                try
                {
                    using var doc = JsonDocument.Parse(line);
                    var root = doc.RootElement;
                    id = root.TryGetProperty("id", out var idProp) ? idProp.GetInt64() : -1;
                    string file = root.GetProperty("file").GetString()!;
                    double difficulty = Calculate(file);
                    Console.WriteLine(JsonSerializer.Serialize(new
                    {
                        id,
                        difficulty,
                        status = "ok",
                    }));
                }
                catch (Exception e)
                {
                    Console.WriteLine(JsonSerializer.Serialize(new
                    {
                        id,
                        difficulty = (double?)null,
                        status = "error",
                        error = e.Message,
                    }));
                }

                Console.Out.Flush();
            }

            return 0;
        }

        private static double Calculate(string path)
        {
            var osu = new OsuBeatmap(path);

            // checkValidity:false because three of the dan courses carry
            // zero-length long notes at the seams where two songs are stapled
            // together (StartTime == EndTime). Quaver's validator rejects the
            // whole chart over them, which would silently drop 3 of the 1106
            // benchmark charts. We demote those LNs to plain notes below
            // instead, which keeps the object count intact.
            Qua? qua = osu.ToQua(checkValidity: false);
            if (qua == null)
                throw new InvalidOperationException("osu -> qua conversion returned null");

            // Quaver only has a Keys (mania) difficulty solver; a 4K chart is
            // Keys4. Anything else is out of the benchmark's scope.
            if (qua.Mode != Quaver.API.Enums.GameMode.Keys4)
                throw new NotSupportedException($"unsupported key mode: {qua.Mode}");

            int demoted = DemoteZeroLengthLongNotes(qua);
            if (demoted > 0)
                Console.Error.WriteLine($"note: demoted {demoted} zero-length long note(s) to plain notes");

            var processor = qua.SolveDifficulty();
            double value = processor.OverallDifficulty;
            if (!double.IsFinite(value))
                throw new InvalidOperationException("non-finite difficulty");
            return value;
        }

        /// <summary>
        ///     Turn long notes whose tail is not after their head into plain
        ///     notes, and report how many were changed.
        /// </summary>
        /// <remarks>
        ///     Only the EndTime is cleared; the head stays where it was, so the
        ///     object still occupies its original row and the note count the
        ///     accuracy metric sees is unchanged. Clearing EndTime is how Quaver
        ///     itself represents a tap (Qua.HitObjects uses EndTime == 0 for
        ///     non-LN objects in the .qua model).
        /// </remarks>
        private static int DemoteZeroLengthLongNotes(Qua qua)
        {
            int demoted = 0;
            foreach (var hitObject in qua.HitObjects)
            {
                if (hitObject.IsLongNote && hitObject.EndTime <= hitObject.StartTime)
                {
                    hitObject.EndTime = 0;
                    demoted++;
                }
            }
            return demoted;
        }
    }
}