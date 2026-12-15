// The gate assistant. One sphere mesh is reshaped into the shell, glass and joints.
// No model downloads or camera access. The static illustration stays if WebGL fails.
(() => {
  'use strict';
  const canvas = document.getElementById('robot');
  const area = document.getElementById('overview');
  const gl = canvas?.getContext('webgl', {alpha: true, antialias: true});
  if (!gl || !area) return;

  const vertex = `
    attribute vec3 point;
    uniform vec3 center, radii, pivot, pose;
    uniform vec2 powers;
    uniform float rotation, aspect;
    varying vec3 local, normal, position;

    vec2 turn(vec2 v, float a) {
      float c = cos(a), s = sin(a);
      return mat2(c,s,-s,c)*v;
    }
    vec3 orient(vec3 v) {
      v.yz = turn(v.yz,pose.y);
      v.xz = turn(v.xz,pose.x);
      v.xy = turn(v.xy,pose.z);
      return v;
    }
    void main() {
      // Intersect each radial direction with a superellipsoid. Higher powers
      // give flatter caps and tighter corners. Its gradient is the normal.
      float h = powers.x, v = powers.y;
      vec3 a = abs(point);
      float r = max(0.000001, pow(a.x,h) + pow(a.z,h));
      float k = pow(r,v/h);
      local = point / pow(k + pow(a.y,v),1.0/v);
      vec3 n = vec3(pow(a.x,h-1.0)*k/r, pow(a.y,v-1.0), pow(a.z,h-1.0)*k/r);
      n *= sign(point)/radii;
      vec3 p = local*radii;
      p.xy = turn(p.xy,rotation);
      n.xy = turn(n.xy,rotation);
      normal = orient(normalize(n));
      position = orient(p + center) + pivot;
      gl_Position = vec4(position.xy / (1.8*vec2(aspect,1.0)),
                         -position.z / 3.0, 1.0 - position.z / 12.0);
    }
  `;

  const fragment = `
    precision highp float;
    varying vec3 local, normal, position;
    uniform int material;
    uniform float eyelid;

    const vec3 ice = vec3(0.49,0.99,1.0);
    const vec3 blue = vec3(0.0,0.53,1.0);
    float band(float x, float center, float width, float blur) {
      return 1.0-smoothstep(width-blur,width+blur,abs(x-center));
    }
    vec3 display(vec2 p, vec3 reflection, float edge) {
      // Two round-ended LED eyes and a curved smile on the visor itself.
      vec2 e = abs(vec2(abs(p.x)-0.335,p.y-0.02));
      float radius = mix(0.016,0.079,eyelid);
      float eye = length(max(e-vec2(0.079-radius,0.104*eyelid),0.0))-radius;
      float smile = length(vec2(max(0.0,abs(p.x)-0.132),
                           p.y+0.298-2.7*min(p.x*p.x,0.0174)))-0.019;
      float d = min(eye,smile);
      vec3 screen = vec3(0.011,0.028,0.073) + vec3(0.0,0.046,0.12)*abs(p.y);
      screen += reflection * (0.13+0.29*edge);
      screen += vec3(0.025,0.11,0.25)*smoothstep(0.32,0.65,p.y-0.09*p.x);
      screen += vec3(0.0,0.12,0.36)*exp(-8.0*abs(d));
      screen += blue*0.65*exp(-34.0*abs(d));
      vec3 light = mix(vec3(0.0,0.77,1.0),ice,smoothstep(-0.013,0.046,-d));
      return mix(screen,light,1.0-smoothstep(-0.006,0.006,d));
    }

    void main() {
      vec3 n = normalize(normal);
      vec3 view = normalize(vec3(0.0,0.0,12.0)-position);
      vec3 r = reflect(-view,n);
      float edge = pow(1.0-clamp(dot(n,view),0.0,1.0),2.3);
      // Studio softboxes and a blue rim light, in camera space.
      float key = dot(n,normalize(vec3(-0.5,0.82,0.52)));
      float softbox = band(r.x,-0.52,0.28,0.095)*band(r.y,0.66,0.145,0.065);
      float strip = band(r.x,0.84,0.07,0.03)*band(r.y,0.27,0.44,0.08);
      vec3 gloss = vec3(0.95,0.98,1.0)*softbox + vec3(0.32,0.68,1.0)*strip;
      gloss += vec3(0.24,0.42,0.75)*smoothstep(0.72,1.0,r.y);
      gloss += vec3(0.17,0.6,1.0)*edge;
      vec3 white = mix(vec3(0.23,0.36,0.60),vec3(0.93,0.965,1.0),
                       smoothstep(-0.77,1.0,key));
      white += 0.35*gloss + vec3(0.2,0.27,0.36)*edge;
      vec3 metal = vec3(0.085,0.14,0.23)+0.39*white+0.35*gloss;
      vec3 dark = vec3(0.016,0.035,0.078)+0.22*gloss+0.06*max(0.0,key);
      vec3 led = blue+vec3(0.33,0.42,0.15)*max(0.0,n.z);
      vec3 color = white;
      if (material == 1) {
        vec2 q = (local.xy+vec2(0.0,0.045))/vec2(0.898,0.725);
        float bezel = pow(pow(abs(q.x),2.8)+pow(abs(q.y),2.8),1.0/2.8);
        float seam = local.z-0.18-0.15*local.y;
        color *= 1.0-0.57*band(seam,0.0,0.009,0.006);
        color *= 1.0-0.26*smoothstep(0.83,0.99,abs(local.x));
        if (local.z > 0.0) {
          color = mix(color,metal,1.0-smoothstep(1.01,1.026,bezel));
          color = mix(color,dark,1.0-smoothstep(0.991,1.002,bezel));
          color = mix(color,display(local.xy,gloss,edge),
                      1.0-smoothstep(0.952,0.968,bezel));
        }
      } else if (material == 2) {
        color = dark;
      } else if (material == 3) {
        color = metal;
      } else if (material == 4) {
        color = led;
      } else if (material == 5) {
        // Circular ear plate recessed into the side of the helmet.
        float t = length(local.xz);
        color = mix(dark,white,smoothstep(0.70,0.74,t));
        color = mix(color,metal,1.0-smoothstep(0.46,0.49,t));
        color = mix(color,white,1.0-smoothstep(0.34,0.39,t));
        color += blue*0.74*exp(-12.0*abs(t-0.61));
        color = mix(color,ice,band(t,0.61,0.061,0.018));
      } else if (material == 6) {
        // Chest plate and reflected sky blue at the bottom of the chin.
        color *= 1.0-0.56*smoothstep(0.27,0.93,local.y);
        color *= 1.0-0.53*band(abs(local.x)-0.21*local.y,0.58,0.008,0.006);
        color += vec3(0.0,0.22,0.6)*exp(-5.0*length(local.xy-vec2(0.0,0.28)));
      }
      gl_FragColor = vec4(color,1.0);
    }
  `;

  function makeRenderer() {
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(program));
    }
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.CULL_FACE);
    const uniform = name => gl.getUniformLocation(program, name);
    const [pivot, pose, aspect, eyelid, material, center, radii, powers, rotation] =
      ['pivot','pose','aspect','eyelid','material','center','radii','powers','rotation'].map(uniform);

    const vertices = [], indices = [];
    const latitude = 48, longitude = 96;
    for (let y = 0; y <= latitude; y++) {
      const v = Math.PI * (y/latitude-0.5);
      for (let x = 0; x <= longitude; x++) {
        const u = 2*Math.PI*x/longitude;
        vertices.push(Math.cos(v)*Math.sin(u), Math.sin(v), Math.cos(v)*Math.cos(u));
      }
    }
    // Small joints need only a quarter of the triangles used by the shell.
    const fullCount = latitude*longitude*6;
    for (const step of [1,2]) {
      for (let y = 0; y < latitude; y += step) {
        for (let x = 0; x < longitude; x += step) {
          const i = y*(longitude+1)+x, j = i+step*(longitude+1);
          indices.push(i,i+step,j, j,i+step,j+step);
        }
      }
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(vertices), gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
    const point = gl.getAttribLocation(program, 'point');
    gl.vertexAttribPointer(point, 3, gl.FLOAT, false, 0, 0);
    gl.enableVertexAttribArray(point);

    const WHITE = 0, HEAD = 1, DARK = 2, METAL = 3, LED = 4, EAR = 5, CHEST = 6;
    function part(surface, offset, size, h = 2, v = 2, angle = 0) {
      gl.uniform1i(material, surface);
      gl.uniform3fv(center, offset);
      gl.uniform3fv(radii, size);
      gl.uniform2f(powers, h, v);
      gl.uniform1f(rotation, angle);
      const small = Math.max(...size) < 0.7;
      gl.drawElements(gl.TRIANGLES, small ? fullCount/4 : fullCount, gl.UNSIGNED_SHORT,
                      small ? fullCount*Uint16Array.BYTES_PER_ELEMENT : 0);
    }

    return function render(yaw, pitch, open) {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.uniform1f(aspect,canvas.width/canvas.height);
      gl.uniform1f(eyelid,open);
      gl.uniform3f(pivot,0.05,0,0);
      gl.uniform3f(pose,0.20,0,0);
      // Neck, collar and articulated shoulders.
      part(DARK,[0,-0.77,0],[0.38,0.42,0.38],2,5);
      part(METAL,[0,-0.69,0],[0.4,0.064,0.4],2,4);
      part(LED,[0,-0.79,0],[0.386,0.022,0.386],2,4);
      part(DARK,[0,-1.04,0],[0.64,0.16,0.56],2,4);
      part(METAL,[0,-0.954,0],[0.57,0.065,0.53],2,4);
      for (const s of [-1,1]) {
        part(DARK,[s*0.91,-1.64,0],[0.4,0.5,0.49],2,2,-s*0.39);
        part(METAL,[s*1.07,-1.66,0],[0.31,0.53,0.48],2,2.4,-s*0.39);
        part(WHITE,[s*1.21,-1.65,0],[0.34,0.57,0.5],2,2.4,-s*0.39);
      }
      part(CHEST,[0,-1.76,0],[0.97,0.77,0.7],2.4,2.3);
      part(DARK,[0,-1.54,0.659],[0.247,0.24,0.085]);
      part(METAL,[0,-1.54,0.688],[0.223,0.215,0.08]);
      part(LED,[0,-1.54,0.727],[0.17,0.17,0.062]);
      part(DARK,[0,-1.54,0.762],[0.115,0.115,0.04]);
      // Helmet and ear cups rotate together, independently of the torso.
      gl.uniform3f(pivot,-0.04,0.485,0.05);
      gl.uniform3f(pose,yaw,pitch,0.083);
      part(HEAD,[0,0,0],[1.39,1.068,1.06],2.55,2.62);
      for (const s of [-1,1]) {
        const angle = -s*Math.PI/2;
        part(DARK,[s*1.337,-0.09,0],[0.489,0.137,0.489],2,4,angle);
        part(LED,[s*1.465,-0.09,0],[0.433,0.04,0.433],2,4,angle);
        part(METAL,[s*1.495,-0.09,0],[0.451,0.053,0.451],2,4,angle);
        part(EAR,[s*1.552,-0.09,0],[0.434,0.135,0.434],2,3.8,angle);
      }
    };
  }

  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let render, frame, timer, last = 0, blink = 0, yaw = 0, pitch = 0, x = 0, y = 0;
  function draw(now) {
    frame = 0;
    if (!render || !canvas.width || !canvas.height) return;
    const step = reduced.matches ? 1 : 1-Math.exp(-Math.min(now-last,32)/90);
    last = now;
    yaw += (x-yaw)*step;
    pitch += (y-pitch)*step;
    const open = blink && !reduced.matches ? Math.min(1,Math.abs(now-blink-92)/92) : 1;
    render(0.36-0.185*yaw,0.018+0.128*pitch,open);
    if (!canvas.dataset.ready && !gl.isContextLost() && gl.getError() === gl.NO_ERROR) {
      canvas.dataset.ready = 'true';
    }
    if (open < 1 || Math.abs(x-yaw)+Math.abs(y-pitch) > 0.003) queue();
  }
  function queue() {
    if (render && !frame) frame = requestAnimationFrame(draw);
  }
  function resize() {
    const {clientWidth:w, clientHeight:h} = canvas;
    if (!w || !h) return;
    // Match the fallback's aspect ratio even when CSS contains it in a narrow column.
    const scale = Math.min(3,Math.max(2,devicePixelRatio));
    const unit = Math.max(1,Math.min(180,Math.round(Math.min(w/6,h/5)*scale)));
    canvas.width = unit*6;
    canvas.height = unit*5;
    queue();
  }
  function start() {
    try {
      render = makeRenderer();
      resize();
      timer = setInterval(() => {
        if (!reduced.matches && !document.hidden && canvas.clientWidth) {
          blink = performance.now();
          queue();
        }
      }, 4650);
    } catch (e) {
      console.warn('Unable to draw the 3D assistant',e);
    }
  }
  canvas.addEventListener('webglcontextlost', event => {
    event.preventDefault();
    clearInterval(timer);
    render = null;
    delete canvas.dataset.ready;
  });
  canvas.addEventListener('webglcontextrestored',start);
  area.addEventListener('pointermove', event => {
    if (reduced.matches || event.pointerType === 'touch') return;
    const box = area.getBoundingClientRect();
    x = 2*(event.clientX-box.left)/box.width-1;
    y = 2*(event.clientY-box.top)/box.height-1;
    queue();
  });
  function rest() { x = y = blink = 0; queue(); }
  area.addEventListener('pointerleave',rest);
  reduced.addEventListener('change',rest);
  new ResizeObserver(resize).observe(canvas);
  start();
})();
