#include "VBMicrolensingLibrary.h"
#include <cstdio>
#include <cmath>
#include <chrono>
// Rotation scan of the issue geometry: count |A(Tol=1e-4) - A(Tol=1e-7)| > 5e-4 and time it.
static double mag(VBMicrolensing& v, double phi, double f) {
  double L[3][3] = {{0,0,1},{-4.5,-1.0,4e-4},{-3600*f,4350*f,3.3}}, g[9];
  for (int i = 0; i < 3; i++) { g[3*i] = L[i][0]*cos(phi)-L[i][1]*sin(phi); g[3*i+1] = L[i][0]*sin(phi)+L[i][1]*cos(phi); g[3*i+2] = L[i][2]; }
  double y1 = 0.5501240*cos(phi)+0.5203780*sin(phi), y2 = 0.5501240*sin(phi)-0.5203780*cos(phi);
  v.SetLensGeometry(3, g); return v.MultiMag2(y1, y2, 3e-4);
}
int main() {
  VBMicrolensing v4, v7; for (auto* v : {&v4, &v7}) { v->SetMethod(VBMicrolensing::Method::Nopoly); v->a1 = 0; }
  v4.Tol = 1e-4; v4.RelTol = 1e-6; v7.Tol = 1e-7; v7.RelTol = 1e-9;
  for (double f : {1.0, 2.0}) {
    double ref = mag(v7, 0, f); int N = 18000, bad = 0; double emax = 0;
    auto t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < N; i++) { double e = fabs(mag(v4, M_PI/2*i/N, f) - ref); if (e > 5e-4) bad++; if (e > emax) emax = e; }
    double us = std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - t0).count() / N;
    printf("companion x%.1f: bad %d / %d, max err %.2e, %.0f us/call\n", f, bad, N, emax, us);
  }
}
