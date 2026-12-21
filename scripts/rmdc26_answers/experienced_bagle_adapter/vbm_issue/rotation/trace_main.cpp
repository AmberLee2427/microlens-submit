#include "VBMicrolensingLibrary.h"
#include <cstdio>
#include <cmath>
#include <cstdlib>
int main(int argc, char** argv) {
  double phi = argc > 1 ? atof(argv[1]) : 0;
  double L[3][3] = {{0,0,1},{-4.5,-1.0,4e-4},{-3600,4350,3.3}};
  double g[9];
  for (int i = 0; i < 3; i++) { g[3*i] = L[i][0]*cos(phi)-L[i][1]*sin(phi); g[3*i+1] = L[i][0]*sin(phi)+L[i][1]*cos(phi); g[3*i+2] = L[i][2]; }
  double y1 = 0.5501240*cos(phi)+0.5203780*sin(phi), y2 = 0.5501240*sin(phi)-0.5203780*cos(phi);
  VBMicrolensing v; v.SetMethod(VBMicrolensing::Method::Nopoly); v.Tol = argc > 2 ? atof(argv[2]) : 1e-4; v.RelTol = v.Tol / 100; v.a1 = 0;
  v.SetLensGeometry(3, g);
  double A = v.MultiMag2(y1, y2, 3e-4);
  printf("\nA=%.10f therr=%g\n", A, v.therr);
}
