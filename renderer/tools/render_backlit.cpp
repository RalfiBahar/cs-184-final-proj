// Yuheng Wang: deterministic headless runner for the backlit-cloud fixture.
// Uses the production COLLADA parser, camera, sidecar loader and volume integrator.
#include "pathtracer/pathtracer.h"
#include "scene/collada/collada.h"
#include "scene/object.h"
#include "scene/light.h"
#include "scene/sphere.h"
#include "util/lodepng.h"
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <stdexcept>
using namespace CGL;
using namespace CGL::SceneObjects;
int main(int argc,char** argv) {
 try {
  if(argc!=9) throw std::runtime_error("Usage: render_backlit scene.dae camera.cam medium.vol output.png width height spp depth");
  const unsigned w=std::stoul(argv[5]),h=std::stoul(argv[6]),spp=std::stoul(argv[7]),depth=std::stoul(argv[8]);
  if(!w||!h||!spp||!depth||w>4096||h>4096||spp>1048576||depth>64) throw std::runtime_error("Invalid render dimensions, samples or depth");
  for(int i=1;i<=3;++i) if(!std::ifstream(argv[i])) throw std::runtime_error(std::string("Cannot read ")+argv[i]);
  Collada::SceneInfo info;
  if(Collada::ColladaParser::load(argv[1],&info)<0) throw std::runtime_error("COLLADA load failed");
  Camera camera;
  std::vector<std::unique_ptr<PointLight>> ownedLights;
  std::vector<std::unique_ptr<SphereObject>> objects;
  std::vector<SceneLight*> lights;
  std::vector<Primitive*> primitives;
  bool hasCamera=false;
  for(auto& n:info.nodes) {
   switch(n.instance->type) {
    case Collada::Instance::CAMERA:
     camera.configure(*static_cast<Collada::CameraInfo*>(n.instance),w,h); hasCamera=true; break;
    case Collada::Instance::LIGHT: {
     auto& l=*static_cast<Collada::LightInfo*>(n.instance);
     if(l.light_type==Collada::LightType::POINT)
      ownedLights.emplace_back(new PointLight(l.spectrum,(n.transform*Vector4D(l.position,1)).to3D()));
     else throw std::runtime_error("This fixture runner supports point lights only; use pathtracer for other scenes");
     lights.push_back(ownedLights.back().get()); break;
    }
    case Collada::Instance::SPHERE: {
     auto& s=*static_cast<Collada::SphereInfo*>(n.instance);
     if(!s.material || !s.material->bsdf) throw std::runtime_error("Sphere needs an explicit material");
     objects.emplace_back(new SphereObject((n.transform*Vector4D(0,0,0,1)).projectTo3D(),s.radius*(n.transform*Vector4D(1,0,0,0)).to3D().norm(),s.material->bsdf));
     auto p=objects.back()->get_primitives(); primitives.insert(primitives.end(),p.begin(),p.end()); break;
    }
    default: throw std::runtime_error("Unsupported geometry in fixture runner; use pathtracer for general scenes");
   }
  }
  if(!hasCamera||lights.empty()||primitives.empty()) throw std::runtime_error("Missing camera, light or geometry");
  // The inherited camera loader does not report malformed input.
  { std::ifstream file(argv[2]); double value;
    for(int i=0;i<30;++i) if(!(file>>value)||!std::isfinite(value))
      throw std::runtime_error("Camera file must contain 30 finite settings");
    std::string extra; if(file>>extra) throw std::runtime_error("Unexpected camera settings");
  }
  camera.load_settings(argv[2]);
  // Camera FOV is retained; compare images at the saved square aspect ratio.
  if(w!=h) throw std::runtime_error("Backlit camera requires square output");
  auto settings=Volume::load_settings(argv[3]);
  BVHAccel bvh(primitives); bvh.total_rays=0; bvh.total_isects=0;
  Scene scene({},lights); PathTracer tracer;
  tracer.bvh=&bvh; tracer.scene=&scene; tracer.envLight=nullptr;
  tracer.medium=settings.medium; tracer.phase=settings.phase;
  tracer.max_ray_depth=depth; tracer.ns_area_light=1; tracer.isAccumBounces=true; tracer.direct_hemisphere_sample=false;
  std::vector<unsigned char> rgba(size_t(w)*h*4);
  std::ofstream linear(std::string(argv[4])+".linear.csv");
  if(!linear) throw std::runtime_error("Cannot open linear output");
  linear<<"x,y,r,g,b\n"<<std::setprecision(17);
  double sum=0; const auto start=std::chrono::steady_clock::now();
  for(unsigned y=0;y<h;++y) {
   for(unsigned x=0;x<w;++x) {
    Volume::RNG rng(settings.seed+uint64_t(y)*w+x); Vector3D L(0);
    for(unsigned s=0;s<spp;++s) {
     const double u=(x+rng.uniform())/w,v=1-(y+rng.uniform())/h;
     const auto sample=tracer.est_radiance_volume(camera.generate_ray(u,v),rng);
     for(int c=0;c<3;++c) if(!std::isfinite(sample[c])||sample[c]<0) throw std::runtime_error("Invalid radiance");
     L+=sample;
    }
    L/=spp; sum+=L.x;
    linear<<x<<','<<y<<','<<L.x<<','<<L.y<<','<<L.z<<'\n';
    for(unsigned c=0;c<3;++c) rgba[4*(size_t(y)*w+x)+c]=static_cast<unsigned char>(255*std::pow(L[c]/(1+L[c]),1/2.2)+.5);
    rgba[4*(size_t(y)*w+x)+3]=255;
   }
   if(y%32==0) std::cerr<<"row "<<y<<'/'<<h<<'\n';
  }
  const double seconds=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
  const unsigned error=lodepng::encode(argv[4],rgba,w,h); if(error) throw std::runtime_error(lodepng_error_text(error));
  std::ofstream meta(std::string(argv[4])+".json");
  meta<<std::setprecision(17)<<"{\"width\":"<<w<<",\"height\":"<<h<<",\"spp\":"<<spp<<",\"depth\":"<<depth<<",\"seed\":"<<settings.seed<<",\"phase_g\":"<<settings.phase_g<<",\"seconds\":"<<seconds<<",\"mean_linear_radiance\":"<<sum/(w*h)<<",\"tone_map\":\"Reinhard, gamma 2.2, exposure 1\"}\n";
  for(auto p:primitives) delete static_cast<Sphere*>(p);
  std::cout<<"Saved "<<argv[4]<<" in "<<seconds<<" s\n";
 } catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
