# Flake رُمح RUMH — يبني الحزمة من مصدر المستودع.
#
# من جذر المستودع:
#   nix build ./packaging/nix        # يبني ./result/bin/rumh
#   nix run ./packaging/nix -- version
#   nix run ./packaging/nix -- run سلام.rumh
#
# ملاحظة: لم تُختبر بتشغيل Nix فعلي بعد؛ رُوجعت يدوياً فقط.
# لا يوجد flake.lock هنا عمداً: يُولَّد عند أول بناء عندك
# ويُثبّت إصدار nixpkgs الذي بنيتَ به.

{
  description = "رُمح RUMH — لغة برمجة عربية أصلية";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      # Linux فقط: هي المنصة المختبرة. macOS غير مختبرة
      # فعلياً وWindows غير مدعومة، فلا نعلن غير Linux.
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = nixpkgs.lib.genAttrs systems;
      pkgsFor = system: import nixpkgs { inherit system; };
    in
    {
      packages = forAllSystems (system:
        let
          pkgs = pkgsFor system;
          rumh = pkgs.callPackage ./default.nix {
            # مصدر المستودع كاملاً، لا مجلد packaging وحده.
            src = ../..;
          };
        in
        {
          default = rumh;
          inherit rumh;
        });

      apps = forAllSystems (system: {
        default = {
          type = "app";
          program = "${self.packages.${system}.default}/bin/rumh";
        };
      });
    };
}
