import { useRef, useState, useEffect } from "react";
import {
  IconCamera,
  IconScan,
  IconUpload,
  IconLeaf,
  IconArrowRight,
  IconX,
  IconSun,
  IconCheck,
} from "../components/Icons";
import { analyzeCropImage, validateImage } from "../services/diagnosisService";
import type { DiagnosisResult } from "../types";
import { Link } from "../router";
import "./home.css";

const steps = [
  {
    Icon: IconSun,
    title: "Find good light",
    text: "Use daylight and avoid strong shadows or glare.",
  },
  {
    Icon: IconLeaf,
    title: "Frame one leaf",
    text: "Show the whole leaf, including any marks or changes in colour.",
  },
  {
    Icon: IconScan,
    title: "Check the focus",
    text: "Tap the leaf on your screen. Make sure the veins look sharp.",
  },
];

export default function HomePage() {
  const modal = useRef<HTMLDialogElement>(null);
  const camera = useRef<HTMLInputElement>(null),
    gallery = useRef<HTMLInputElement>(null);
  const request = useRef(0);
  const [photo, setPhoto] = useState("");
  const [sample, setSample] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<DiagnosisResult>();
  useEffect(
    () => () => {
      request.current++;
    },
    [],
  );
  function reset() {
    request.current++;
    setPhoto("");
    setBusy(false);
    setError("");
    setSample(false);
    setResult(undefined);
  }
  function open(demo = false) {
    reset();
    modal.current?.showModal();
    if (demo) {
      setSample(true);
      setBusy(true);
      const id = request.current;
      setTimeout(() => {
        if (id === request.current) setBusy(false);
      }, 1500);
    }
  }
  async function select(file?: File) {
    if (!file) return;
    reset();
    const id = request.current;
    const check = validateImage(file);
    if (!check.valid) {
      setError(
        check.errorKey === "errTooLarge"
          ? "Choose an image under 10 MB."
          : "Choose a JPEG, PNG, WebP or supported HEIC image.",
      );
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => {
      if (id === request.current)
        setError("Cannot read this file. Try another photo.");
    };
    reader.onload = async () => {
      const image = new Image();
      image.src = String(reader.result);
      try {
        await image.decode();
        if (id === request.current) setPhoto(image.src);
      } catch {
        if (id === request.current)
          setError("Cannot open this image. Try a JPEG or PNG.");
      }
    };
    reader.readAsDataURL(file);
  }
  async function analyze() {
    const id = ++request.current;
    setError("");
    setBusy(true);
    try {
      const data = await analyzeCropImage({ image: photo });
      if (
        !data.disease ||
        !Array.isArray(data.recommendations) ||
        !Number.isFinite(data.confidence)
      )
        throw new Error();
      if (id === request.current) setResult(data);
    } catch (e) {
      if (id === request.current)
        setError(
          (e as { userMessage?: string }).userMessage ||
            "Analysis unavailable. Check your connection and try again.",
        );
    } finally {
      if (id === request.current) setBusy(false);
    }
  }
  return (
    <div className="orchard">
      <section className="orchardHero">
        <div>
          <div className="overline">
            <IconLeaf size={17} /> Crop health for African farms
          </div>
          <h1>
            Healthy crops.
            <br />
            <em>Better harvests.</em>
          </h1>
          <p>
            Take a photo of a leaf to check for possible diseases and learn what
            to do next.
          </p>
          <div className="orchardActions">
            <button onClick={() => open()}>
              <IconCamera />
              Scan your crop
            </button>
            <button className="quiet" onClick={() => open(true)}>
              Try a sample <IconArrowRight size={17} />
            </button>
          </div>
          <div className="hint">
            <IconCheck size={16} /> No account needed
          </div>
        </div>
        <button
          className="leafView"
          onClick={() => open(true)}
          aria-label="Run cassava sample scan"
        >
          <img
            src="/cassava-example.webp"
            alt="Illustration of a cassava leaf"
          />
          <span className="sampleTag">● Sample scan</span>
          <span className="finder" />
          <span className="caption">
            <span>
              <small>FIELD SAMPLE 01</small>Cassava
            </span>
            <span className="scanSymbol">
              <IconScan size={26} />
            </span>
          </span>
        </button>
      </section>
      <section className="guide">
        <h2>Get a clearer scan</h2>
        <div>
          {steps.map(({ Icon, title, text }) => (
            <div key={title}>
              <Icon size={26} />
              <h3>{title}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>
      <section className="farmStory">
        <img
          loading="lazy"
          src="/kebeera-scan-hero.jpg"
          alt="Farmer inspecting a crop"
        />
        <div>
          <div className="overline">Beyond the scan</div>
          <h2>Follow your farm through the season.</h2>
          <p>
            Keep your scan history, check the weather and ask follow-up
            questions in the farmer portal.
          </p>
          <Link to="/product">Explore Kebeera →</Link>
        </div>
      </section>
      <dialog id="crop-scanner" ref={modal} onClose={reset} aria-labelledby="scan-title">
        <button
          className="dismiss"
          aria-label="Close scanner"
          onClick={() => modal.current?.close()}
        >
          <IconX />
        </button>
        <h2 id="scan-title">
          {sample
            ? "Sample scan"
            : result
              ? "Scan results"
              : photo
                ? "Review your photo"
                : "Scan your crop"}
        </h2>
        {!sample && !photo ? (
          <div
            className="dropLeaf"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              select(e.dataTransfer.files[0]);
            }}
          >
            <IconLeaf size={42} />
            <p>Choose a clear photo of one leaf or drop it here.</p>
            <input
              hidden
              type="file"
              accept="image/*"
              capture="environment"
              ref={camera}
              onChange={(e) => select(e.target.files?.[0])}
            />
            <input
              hidden
              type="file"
              accept="image/*"
              ref={gallery}
              onChange={(e) => select(e.target.files?.[0])}
            />
            <button onClick={() => camera.current?.click()}>
              <IconCamera />
              Take a photo
            </button>
            <button className="quiet" onClick={() => gallery.current?.click()}>
              <IconUpload />
              Choose a photo
            </button>
            <p>Up to 10 MB · JPEG, PNG, WebP or HEIC where supported</p>
          </div>
        ) : (
          <div className={"reviewLeaf " + (busy ? "sweeping" : "")}>
            <img
              alt={sample ? "Cassava example" : "Selected leaf"}
              src={sample ? "/cassava-example.webp" : photo}
            />
          </div>
        )}
        <div aria-live="polite">
          {busy ? (
            <p>{sample ? "Simulating a scan…" : "Analyzing your photo…"}</p>
          ) : sample ? (
            <>
              <h3>Cassava · Check the yellow patches</h3>
              <p>
                Compare nearby leaves for similar marks. If the pattern spreads,
                ask an extension officer to inspect the plant.
              </p>
              <p>
                Illustrative example using a generated image and a preset
                result.
              </p>
            </>
          ) : result ? (
            <>
              {result.confidence < 50 ? (
                <p>Unclear result. Try a sharper photo in daylight.</p>
              ) : (
                <>
                  <h3>
                    {result.crop} · {result.disease}
                  </h3>
                  <p>
                    Preliminary finding. Confirm with an agricultural adviser
                    before treatment.
                  </p>
                  <ul>
                    {result.recommendations.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </>
              )}
            </>
          ) : photo ? (
            <p>
              Analyze sends this photo to Kebeera for a preliminary crop check.
            </p>
          ) : null}
          {error && <p role="alert">{error}</p>}
        </div>
        {!busy && (
          <div className="orchardActions">
            {photo && !result && (
              <button onClick={analyze}>
                <IconScan />
                Analyze photo
              </button>
            )}
            {(photo || sample) && (
              <button
                className={sample || result ? "" : "quiet"}
                onClick={reset}
              >
                {sample
                  ? "Scan your crop"
                  : result
                    ? "New scan"
                    : "Change photo"}
              </button>
            )}
          </div>
        )}
      </dialog>
    </div>
  );
}
