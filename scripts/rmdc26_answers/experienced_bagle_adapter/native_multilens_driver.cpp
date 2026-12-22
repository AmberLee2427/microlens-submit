// Evaluate the custom VBM copy shipped in Gulls without changing that checkout.
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>
#include "VBMicrolensingLibrary.h"

#ifdef GULLS_VBM_SHARED
namespace {
thread_local std::string last_error;
}

extern "C" {
const char *gulls_vbm_error() { return last_error.c_str(); }

void *gulls_vbm_new() {
    try {
        auto *model = new VBMicrolensing;
        model->SetMethod(VBMicrolensing::Method::Nopoly);
        VBMicrolensing::TimeoutConfig limits;
        limits.root_solver_seconds = 10;
        limits.magnification_seconds = 10;
        limits.astrometry_seconds = 10;
        model->SetTimeouts(limits);
        return model;
    } catch (const std::exception &error) {
        last_error = error.what();
        return nullptr;
    }
}

void gulls_vbm_delete(void *pointer) {
    delete static_cast<VBMicrolensing *>(pointer);
}

void gulls_vbm_configure(void *pointer, double tol, double reltol, double a1, int astro) {
    auto *model = static_cast<VBMicrolensing *>(pointer);
    model->Tol = tol;
    model->RelTol = reltol;
    model->a1 = a1;
    model->astrometry = astro != 0;
}

int gulls_vbm_geometry(void *pointer, int count, double *parameters) {
    try {
        static_cast<VBMicrolensing *>(pointer)->SetLensGeometry(count, parameters);
        return 0;
    } catch (const std::exception &error) {
        last_error = error.what();
        return 1;
    }
}

int gulls_vbm_evaluate(void *pointer, int single, double x, double y, double rho, double *output) {
    try {
        auto *model = static_cast<VBMicrolensing *>(pointer);
        output[0] = single ? model->ESPLMag2(x, rho) : model->MultiMag2(x, y, rho);
        output[1] = model->astrox1;
        output[2] = model->astrox2;
        return 0;
    } catch (const std::exception &error) {
        last_error = error.what();
        return 1;
    }
}
}
#else
int main() {
    int count;
    std::string method;
    double x, y, rho;
    std::cout << std::setprecision(17);
    while (std::cin >> count >> method >> x >> y >> rho) {
        std::vector<double> geometry(3 * count);
        for (double &value : geometry) {
            if (!(std::cin >> value)) return 2;
        }
        VBMicrolensing model;
        if (method == "Nopoly") model.SetMethod(VBMicrolensing::Method::Nopoly);
        else if (method == "Singlepoly") model.SetMethod(VBMicrolensing::Method::Singlepoly);
        else if (method == "Multipoly") model.SetMethod(VBMicrolensing::Method::Multipoly);
        else return 3;
        model.Tol = 1e-4;
        model.RelTol = 1e-6;
        model.a1 = 0;
        model.astrometry = true;
        VBMicrolensing::TimeoutConfig limits;
        limits.root_solver_seconds = 5;
        limits.magnification_seconds = 5;
        limits.astrometry_seconds = 5;
        model.SetTimeouts(limits);
        try {
            model.SetLensGeometry(count, geometry.data());
            const double magnification = model.MultiMag2(x, y, rho);
            std::cout << "RESULT " << magnification << ' '
                      << model.astrox1 << ' ' << model.astrox2 << std::endl;
        } catch (const std::exception &error) {
            std::cerr << error.what() << std::endl;
            return 4;
        }
    }
}
#endif
