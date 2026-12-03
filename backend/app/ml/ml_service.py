import gc
import os
import torch
import torch.nn as nn
import torchvision.transforms as transforms
import numpy as np
from PIL import Image
import cv2
from typing import Tuple, Dict, Any, Callable

from app.config import settings
from app.ml.model import get_model

try:
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
except Exception:
    pass

class MLService:
    def __init__(self):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.classes = ["glaucoma", "normal"]
        self.model = None
        self.dr_model = None
        self._load_model()
        self._load_dr_model()

    def _load_model(self):
        try:
            weights_path = settings.MODEL_PATH
            if not os.path.exists(weights_path):
                print(f"ERROR: Glaucoma model weights not found at {weights_path}.")
                self.model = None
                return

            # Model architecture (2 classes: glaucoma, normal)
            model = get_model(num_classes=2, pretrained=False)
            model.load_state_dict(
                torch.load(weights_path, map_location=self.device)
            )
            model = model.to(self.device)
            model.eval()
            for param in model.parameters():
                param.requires_grad_(False)
            self.model = model
            gc.collect()
            print(f"ML Model loaded successfully on {self.device} from {weights_path}")
        except Exception as e:
            print(f"Error loading glaucoma model: {e}")
            self.model = None

    def _load_dr_model(self):
        try:
            weights_path = settings.DR_MODEL_PATH
            if not os.path.exists(weights_path):
                print(
                    f"Notice: DR model weights not found at {weights_path}. "
                    "DR ML inference is disabled until best_dr_model.pth is provided."
                )
                self.dr_model = None
                return

            # Model architecture (5 classes: No DR, Mild, Moderate, Severe, Proliferative)
            dr_model = get_model(num_classes=5, pretrained=False)
            dr_model.load_state_dict(
                torch.load(weights_path, map_location=self.device)
            )
            dr_model = dr_model.to(self.device)
            dr_model.eval()
            for param in dr_model.parameters():
                param.requires_grad_(False)
            self.dr_model = dr_model
            gc.collect()
            print(f"DR ML Model loaded successfully on {self.device} from {weights_path}")
        except Exception as e:
            print(f"Error loading DR model: {e}")
            self.dr_model = None

    def analyze_image_quality(self, image_path: str) -> Dict[str, Any]:
        """
        Analyzes the uploaded image for focus, lighting, and clarity.
        Returns quality label ('Good' or 'Poor') and scores.
        """
        try:
            img = cv2.imread(image_path)
            if img is None:
                return {
                    "quality": "Poor",
                    "focus": 0.0,
                    "lighting": 0.0,
                    "clarity": 0.0,
                    "details": "Could not read image file"
                }

            # 1. Focus check (Laplacian variance)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()
            # Normalize to 0-1 scale (variance of 100+ is considered sharp)
            focus_score = min(lap_var / 150.0, 1.0)

            # 2. Lighting check (mean intensity)
            mean_intensity = np.mean(gray)
            # Optimal lighting is in the middle (80 - 180)
            if mean_intensity < 40 or mean_intensity > 230:
                lighting_score = 0.3
            else:
                # Normalize based on distance from center (128)
                diff = abs(mean_intensity - 128)
                lighting_score = max(0.4, 1.0 - (diff / 128.0))

            # 3. Clarity check (Contrast / Histogram spread)
            hist = cv2.calcHist([gray], [0], None, [256], [0, 256])
            # Percentiles of histogram
            cumulative = np.cumsum(hist) / np.sum(hist)
            p10 = np.searchsorted(cumulative, 0.1)
            p90 = np.searchsorted(cumulative, 0.9)
            contrast = p90 - p10
            # Normalize (contrast of 100+ is good)
            clarity_score = min(contrast / 150.0, 1.0)

            # Combine scores
            overall_score = (focus_score + lighting_score + clarity_score) / 3.0
            quality = "Good" if overall_score > 0.6 and focus_score > 0.4 else "Poor"

            return {
                "quality": quality,
                "focus": float(round(focus_score, 2)),
                "lighting": float(round(lighting_score, 2)),
                "clarity": float(round(clarity_score, 2)),
                "details": f"Overall: {quality} (Focus: {focus_score:.2f}, Light: {lighting_score:.2f}, Clarity: {clarity_score:.2f})"
            }
        except Exception as e:
            return {
                "quality": "Poor",
                "focus": 0.5,
                "lighting": 0.5,
                "clarity": 0.5,
                "details": f"Error calculating quality: {str(e)}"
            }

    def _run_gradcam_inference(
        self,
        model: nn.Module,
        input_tensor: torch.Tensor,
        select_class_idx: Callable[[torch.Tensor], int],
        image_path: str,
        heatmap_path: str,
        fallback_size: Tuple[int, int] = (224, 224),
    ) -> torch.Tensor:
        """
        Runs memory-efficient EfficientNet-B3 inference + Grad-CAM.
        Features[0:8] run under torch.no_grad() and all weights are frozen so
        autograd only tracks features[8] -> classifier, avoiding OOM on 512MB hosts.
        """
        with torch.no_grad():
            feat = input_tensor
            for idx in range(8):
                feat = model.features[idx](feat)
        feat = feat.detach()

        act = model.features[8][0](feat)
        act.requires_grad_(True)
        act.retain_grad()

        h = model.features[8][1](act)
        h = model.features[8][2](h)
        h = model.avgpool(h)
        h = torch.flatten(h, 1)
        outputs = model.classifier(h)

        probs = torch.softmax(outputs, dim=1).squeeze(0).detach()
        class_idx = select_class_idx(probs)
        outputs[0, class_idx].backward()

        grads_tensor = act.grad[0].detach() if act.grad is not None else None
        acts_tensor = act[0].detach()

        if grads_tensor is not None:
            weights = torch.mean(grads_tensor, dim=(1, 2), keepdim=True)
            cam = torch.sum(weights * acts_tensor, dim=0)
            cam = torch.relu(cam)

            cam_np = cam.cpu().numpy()
            cam_min, cam_max = cam_np.min(), cam_np.max()
            if cam_max > cam_min:
                cam_np = (cam_np - cam_min) / (cam_max - cam_min)
            else:
                cam_np = np.zeros_like(cam_np)

            original_img = cv2.imread(image_path)
            if original_img is not None:
                original_img = cv2.resize(original_img, (400, 400))
                cam_resized = cv2.resize(cam_np, (400, 400))
                cam_heatmap = cv2.applyColorMap(np.uint8(255 * cam_resized), cv2.COLORMAP_JET)
                overlaid = cv2.addWeighted(original_img, 0.6, cam_heatmap, 0.4, 0)
                cv2.imwrite(heatmap_path, overlaid)
            else:
                cv2.imwrite(heatmap_path, np.uint8(255 * cv2.resize(cam_np, fallback_size)))
        else:
            self._write_fallback_heatmap(image_path, heatmap_path)

        del feat, act, h, outputs, grads_tensor, acts_tensor
        gc.collect()
        return probs

    def predict_glaucoma(self, image_path: str, save_heatmap_dir: str) -> Tuple[Dict[str, Any], str]:
        """
        Runs PyTorch inference on the retinal image.
        Generates a Grad-CAM heatmap and saves it in `save_heatmap_dir`.
        Returns prediction details (probability, confidence, risk_category, class) and the heatmap file path.
        """
        # Set up output paths
        filename = os.path.basename(image_path)
        heatmap_filename = f"heatmap_{filename}"
        heatmap_path = os.path.join(save_heatmap_dir, heatmap_filename)

        if self.model is None:
            raise RuntimeError(
                f"Glaucoma ML model is not loaded. Expected weights at {settings.MODEL_PATH}."
            )

        try:
            # Preprocessing
            with Image.open(image_path) as raw_image:
                image = raw_image.convert("RGB")
                preprocess = transforms.Compose([
                    transforms.Resize((224, 224)),
                    transforms.ToTensor(),
                    transforms.Normalize(
                        mean=[0.485, 0.456, 0.406],
                        std=[0.229, 0.224, 0.225]
                    )
                ])
                input_tensor = preprocess(image).unsqueeze(0).to(self.device)

            probs = self._run_gradcam_inference(
                model=self.model,
                input_tensor=input_tensor,
                select_class_idx=lambda p: 0 if p[0].item() > p[1].item() else 1,
                image_path=image_path,
                heatmap_path=heatmap_path,
                fallback_size=(224, 224),
            )
            del input_tensor

            glaucoma_prob = probs[0].item()
            normal_prob = probs[1].item()

            # We predict glaucoma if glaucoma_prob > normal_prob
            pred_class = "glaucoma" if glaucoma_prob > normal_prob else "normal"
            confidence = glaucoma_prob if pred_class == "glaucoma" else normal_prob

            # Define risk category based on glaucoma probability
            if glaucoma_prob >= 0.7:
                risk_category = "High"
            elif glaucoma_prob >= 0.35:
                risk_category = "Medium"
            else:
                risk_category = "Low"

            return {
                "prediction_class": pred_class,
                "probability": float(round(glaucoma_prob, 4)),
                "confidence": float(round(confidence, 4)),
                "risk_category": risk_category
            }, heatmap_path

        except Exception as e:
            print(f"Error during Glaucoma ML inference: {e}")
            raise RuntimeError(f"Glaucoma ML inference failed: {e}") from e

    def predict_dr(self, image_path: str, save_heatmap_dir: str, diabetes_duration: float = 0.0) -> Tuple[Dict[str, Any], str]:
        """
        Runs PyTorch inference on the retinal image using the 5-class DR model.
        Generates a Grad-CAM heatmap and saves it in `save_heatmap_dir`.
        Returns prediction details (probability, confidence, risk_category, class) and the heatmap file path.
        """
        filename = os.path.basename(image_path)
        heatmap_filename = f"heatmap_dr_{filename}"
        heatmap_path = os.path.join(save_heatmap_dir, heatmap_filename)

        if self.dr_model is None:
            return {
                "prediction_class": "Model Not Loaded",
                "probability": 0.0,
                "confidence": 0.0,
                "risk_category": "Low"
            }, ""

        try:
            # Preprocessing
            with Image.open(image_path) as raw_image:
                image = raw_image.convert("RGB")
                preprocess = transforms.Compose([
                    transforms.Resize((512, 512)),
                    transforms.ToTensor(),
                    transforms.Normalize(
                        mean=[0.485, 0.456, 0.406],
                        std=[0.229, 0.224, 0.225]
                    )
                ])
                input_tensor = preprocess(image).unsqueeze(0).to(self.device)

            probs = self._run_gradcam_inference(
                model=self.dr_model,
                input_tensor=input_tensor,
                select_class_idx=lambda p: int(torch.argmax(p).item()),
                image_path=image_path,
                heatmap_path=heatmap_path,
                fallback_size=(512, 512),
            )
            del input_tensor

            pred_class_idx = int(torch.argmax(probs).item())
            dr_classes = ["No DR", "Mild", "Moderate", "Severe", "Proliferative"]
            pred_class = dr_classes[pred_class_idx]
            confidence = probs[pred_class_idx].item()

            # Probability of DR is 1.0 - probability of class 0 (No DR)
            dr_prob = 1.0 - probs[0].item()

            # Define risk category based on predicted class index
            if pred_class_idx in [3, 4]:
                risk_category = "High"
            elif pred_class_idx == 2:
                risk_category = "Medium"
            else:
                risk_category = "Low"

            return {
                "prediction_class": pred_class,
                "probability": float(round(dr_prob, 4)),
                "confidence": float(round(confidence, 4)),
                "risk_category": risk_category
            }, heatmap_path

        except Exception as e:
            print(f"Error during DR ML inference: {e}")
            raise RuntimeError(f"DR ML inference failed: {e}") from e

    def _get_mock_dr_prediction(self, image_path: str, heatmap_path: str, diabetes_duration: float = 0.0) -> Tuple[Dict[str, Any], str]:
        """
        Fallback DR screening analyzer used when best_dr_model.pth is not available.
        Combines green-channel retinal lesion saliency (microvascular dark anomalies +
        bright exudates) with patient diabetes duration and saves a lesion heatmap.
        """
        lesion_score = 0.0
        saliency_written = False

        try:
            img = cv2.imread(image_path)
            if img is not None:
                resized = cv2.resize(img, (300, 300))
                gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

                # Eroded fundus foreground mask to ignore dark circular scanner borders
                fg_mask = (gray > 15).astype(np.uint8) * 255
                erode_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
                fg_mask = cv2.erode(fg_mask, erode_kernel)
                if np.count_nonzero(fg_mask) < 0.05 * fg_mask.size:
                    fg_mask = np.ones_like(gray, dtype=np.uint8) * 255

                green = resized[:, :, 1]
                clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
                g_norm = clahe.apply(green)

                lesion_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
                blackhat = cv2.morphologyEx(g_norm, cv2.MORPH_BLACKHAT, lesion_kernel)
                tophat = cv2.morphologyEx(g_norm, cv2.MORPH_TOPHAT, lesion_kernel)

                mask_bool = fg_mask > 0
                dark_vals = blackhat[mask_bool].astype(np.float32)
                bright_vals = tophat[mask_bool].astype(np.float32)

                dark_energy = float(np.percentile(dark_vals, 97)) / 255.0 if dark_vals.size else 0.0
                bright_energy = float(np.percentile(bright_vals, 98)) / 255.0 if bright_vals.size else 0.0
                lesion_score = float(np.clip(0.55 * dark_energy + 0.45 * bright_energy, 0.0, 1.0))

                # Build lesion-focused saliency heatmap
                combined_map = (
                    0.6 * blackhat.astype(np.float32) + 0.4 * tophat.astype(np.float32)
                ) * (fg_mask.astype(np.float32) / 255.0)
                combined_map = cv2.GaussianBlur(combined_map, (21, 21), 0)
                map_min, map_max = float(combined_map.min()), float(combined_map.max())
                if map_max > map_min:
                    norm_map = (combined_map - map_min) / (map_max - map_min)
                else:
                    norm_map = np.zeros_like(combined_map)

                orig_400 = cv2.resize(img, (400, 400))
                cam_400 = cv2.resize(norm_map, (400, 400))
                heatmap_color = cv2.applyColorMap(np.uint8(255 * cam_400), cv2.COLORMAP_JET)
                overlaid = cv2.addWeighted(orig_400, 0.6, heatmap_color, 0.4, 0)
                cv2.imwrite(heatmap_path, overlaid)
                saliency_written = True
        except Exception as e:
            print(f"Fallback DR image analysis error: {e}")

        if not saliency_written:
            self._write_fallback_heatmap(image_path, heatmap_path)

        # Combine image lesion cues with clinical diabetes duration
        duration_score = min(max(diabetes_duration, 0.0) / 14.0, 1.0)
        if diabetes_duration > 0.0:
            dr_prob = float(np.clip(0.50 * lesion_score + 0.50 * duration_score, 0.04, 0.96))
        else:
            dr_prob = float(np.clip(0.65 * lesion_score, 0.02, 0.78))

        if dr_prob >= 0.82:
            pred_class = "Proliferative"
            risk = "High"
            confidence = min(0.92, 0.78 + (dr_prob - 0.82) * 0.6)
        elif dr_prob >= 0.65:
            pred_class = "Severe"
            risk = "High"
            confidence = 0.76 + (dr_prob - 0.65) * 0.4
        elif dr_prob >= 0.42:
            pred_class = "Moderate"
            risk = "Medium"
            confidence = 0.72 + (dr_prob - 0.42) * 0.3
        elif dr_prob >= 0.22:
            pred_class = "Mild"
            risk = "Low"
            confidence = 0.70 + (dr_prob - 0.22) * 0.3
        else:
            pred_class = "No DR"
            risk = "Low"
            confidence = max(0.75, 1.0 - dr_prob)

        return {
            "prediction_class": pred_class,
            "probability": float(round(dr_prob, 4)),
            "confidence": float(round(confidence, 4)),
            "risk_category": risk
        }, heatmap_path

    def _write_fallback_heatmap(self, image_path: str, heatmap_path: str):
        try:
            img = cv2.imread(image_path)
            if img is None:
                img = np.zeros((400, 400, 3), dtype=np.uint8)
            img = cv2.resize(img, (400, 400))
            
            # Create a simulated circular heatmap at the center (representing optic nerve area)
            h, w, _ = img.shape
            mask = np.zeros((h, w), dtype=np.float32)
            cv2.circle(mask, (int(w/2), int(h/2)), int(w/4), 1.0, -1)
            mask = cv2.GaussianBlur(mask, (101, 101), 0)
            mask = mask / mask.max()
            
            heatmap = cv2.applyColorMap(np.uint8(255 * mask), cv2.COLORMAP_JET)
            overlaid = cv2.addWeighted(img, 0.6, heatmap, 0.4, 0)
            cv2.imwrite(heatmap_path, overlaid)
        except Exception as e:
            print(f"Error writing fallback heatmap: {e}")

    def _get_mock_prediction(self, image_path: str, heatmap_path: str) -> Tuple[Dict[str, Any], str]:
        # If model loading failed, generate reasonable predictions based on image analysis
        # We can seed it so the same image gives same result, or use variance as a seed
        try:
            img = cv2.imread(image_path)
            # Use average color of the image center to make a pseudo-deterministic prediction
            center_val = np.mean(img[150:250, 150:250]) if img is not None else 128
            prob = 0.12 if center_val > 100 else 0.84
        except Exception:
            prob = 0.45

        pred_class = "glaucoma" if prob > 0.5 else "normal"
        confidence = prob if pred_class == "glaucoma" else (1 - prob)
        risk = "High" if prob > 0.7 else ("Medium" if prob > 0.35 else "Low")
        
        self._write_fallback_heatmap(image_path, heatmap_path)
        
        return {
            "prediction_class": pred_class,
            "probability": float(round(prob, 4)),
            "confidence": float(round(confidence, 4)),
            "risk_category": risk
        }, heatmap_path

ml_service = MLService()
