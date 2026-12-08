import argparse
import hashlib
import json
import math
import random
import time
import traceback
from pathlib import Path

LIMIT = 2048
SEED = 20261208


def save(name, data):
    path = RUN / name
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prompt(sample, variant, prior=None):
    out = ["配信中。順番が決まっている記憶をもとに、覚えていることを自分の言葉で話す。記憶にない出来事や具体は足さない。"]
    if prior is not None:
        out.extend(["【直前に話したこと】", prior])
    if variant in ("C", "D"):
        out.extend(["【コア】", " ／ ".join(sample["core"])])
    if variant in ("B", "C", "D"):
        out.extend(["【属性】", " ／ ".join(sample["attributes"])])
    out.append("【記憶の要素・発話順】")
    out.extend(f"{i}. {e}" for i, e in enumerate(sample["elements"], 1))
    out.append("【発話】")
    return "\n".join(out) + "\n"


def main():
    result = {"status": "running", "initialization": "unadapted base + newly initialized PEFT LoRA",
              "r": 16, "alpha": 32, "lr": 0.0001, "epochs": 2, "accumulation": 4, "seed": SEED,
              "input_format_trained": "C", "max_sequence_tokens": LIMIT, "updates": [], "generated": []}
    if (RUN / "gpu_result.json").exists() or (RUN / "adapter").exists():
        raise RuntimeError("run already used")
    save("gpu_result.json", result)
    try:
        import torch
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        from tokenizers import Tokenizer
        from transformers import AutoModelForMultimodalLM, BitsAndBytesConfig

        preflight = json.loads((RUN / "preflight.json").read_text(encoding="utf-8"))
        dataset = json.loads((RUN / "dataset.json").read_text(encoding="utf-8"))
        assert preflight["dataset_sha256"] == digest(RUN / "dataset.json")
        assert preflight["base_config_sha256"] == digest(BASE / "config.json")
        assert preflight["tokenizer_sha256"] == digest(BASE / "tokenizer.json")
        config = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
        assert "Gemma4UnifiedForConditionalGeneration" in config["architectures"]
        assert not (BASE / "adapter_config.json").exists()
        base_file = BASE / "model.safetensors"
        base_before = base_file.stat()
        assert base_before.st_size == 23919549408
        if not torch.cuda.is_available():
            raise RuntimeError("GPU unavailable")
        free, total = torch.cuda.mem_get_info(0)
        result["gpu"] = {"name": torch.cuda.get_device_name(0), "free_bytes": free, "total_bytes": total}
        if free < 14 * 1024**3:
            raise RuntimeError(f"GPU free memory below 14 GiB: {free}")
        torch.manual_seed(SEED)
        device = torch.device("cuda:0")
        tokenizer = Tokenizer.from_file(str(BASE / "tokenizer.json"))
        eos, bos = preflight["eos"], preflight["bos"]

        def tokens(text):
            return tokenizer.encode(text, add_special_tokens=False).ids

        def batch(row):
            prefix = [bos] + tokens(prompt(row, "C"))
            target = tokens(row["target"]) + [eos]
            ids = prefix + target
            assert len(ids) <= LIMIT
            return dict(input_ids=torch.tensor([ids], device=device), attention_mask=torch.ones((1,len(ids)),device=device,dtype=torch.long),
                        logits_to_keep=torch.arange(len(prefix)-1,len(ids),device=device),
                        labels=torch.tensor([[-100]+target],device=device))

        print("Loading local unadapted base", flush=True)
        quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                  bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.bfloat16)
        model = AutoModelForMultimodalLM.from_pretrained(
            str(BASE), local_files_only=True, quantization_config=quant, torch_dtype=torch.bfloat16,
            device_map={"": "cuda:0"}, low_cpu_mem_usage=True, attn_implementation="sdpa")
        suffixes = ("q_proj","k_proj","v_proj","o_proj")
        targets = [n for n,_ in model.named_modules()
                   if n.startswith("model.language_model.layers.") and n.rsplit(".",1)[-1] in suffixes]
        counts = {s:sum(n.endswith("."+s) for n in targets) for s in suffixes}
        layers = model.config.text_config.num_hidden_layers
        assert layers and counts["q_proj"] == counts["o_proj"] == layers
        model.config.use_cache = False
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True,
                                               gradient_checkpointing_kwargs={"use_reentrant":False})
        model = get_peft_model(model,LoraConfig(r=result["r"],lora_alpha=result["alpha"],lora_dropout=0.05,
                                               bias="none",task_type="CAUSAL_LM",target_modules=targets))
        trainable = [(n,p) for n,p in model.named_parameters() if p.requires_grad]
        matrices_b = [p for n,p in trainable if ".lora_B." in n]
        assert len(matrices_b) == len(targets)
        assert all(".lora_" in n and ".language_model.layers." in n for n,_ in trainable)
        assert all(p.detach().count_nonzero().item() == 0 for p in matrices_b)
        result.update(trainable_parameters=sum(p.numel() for _,p in trainable),
                      fresh_lora_B_all_zero=True, target_projection_counts=counts)
        save("gpu_result.json", result)

        def target_loss():
            model.eval()
            denom = 0
            numerator = 0.0
            with torch.no_grad():
                for row in dataset["test"]:
                    args = batch(row)
                    n = args["labels"].numel()-1
                    loss = float(model(**args,use_cache=False).loss)
                    if not math.isfinite(loss):
                        raise RuntimeError(f"non-finite heldout loss for {row['id']}")
                    numerator += loss*n
                    denom += n
            return dict(mean=numerator/denom, tokens=denom)

        result["heldout_before"] = target_loss()
        optimizer = torch.optim.AdamW([p for _,p in trainable],lr=result["lr"],weight_decay=0.0)
        gradients = result["accumulation"]
        rows = dataset["train"]
        assert len(rows) % gradients == 0
        rng = random.Random(SEED)
        before = time.monotonic()
        for epoch in range(1,result["epochs"]+1):
            order = rows[:]
            rng.shuffle(order)
            model.train()
            losses = []
            for row in order:
                loss = model(**batch(row),use_cache=False).loss
                value = float(loss.detach())
                if not math.isfinite(value):
                    raise RuntimeError(f"non-finite train loss for {row['id']}")
                (loss/gradients).backward()
                losses.append(value)
                if len(losses) == gradients:
                    norm = float(torch.nn.utils.clip_grad_norm_([p for _,p in trainable],1.0,error_if_nonfinite=True))
                    optimizer.step()
                    optimizer.zero_grad(set_to_none=True)
                    update = len(result["updates"])+1
                    mean = sum(losses)/len(losses)
                    result["updates"].append(dict(update=update,epoch=epoch,loss=mean,grad_norm=norm))
                    losses.clear()
                    print(f"epoch {epoch} update {update}: loss {mean:.4f}",flush=True)
                    save("gpu_result.json",result)
        result["train_seconds"] = round(time.monotonic()-before,2)
        result["heldout_after"] = target_loss()
        result["updated_lora_B_count"] = sum(p.detach().count_nonzero().item() > 0 for p in matrices_b)
        assert result["updated_lora_B_count"] > 0
        model.save_pretrained(RUN / "adapter",safe_serialization=True)
        result["adapter_sha256"] = digest(RUN / "adapter/adapter_model.safetensors")
        result["status"] = "trained"
        save("gpu_result.json",result)
        print(f"New adapter saved in {result['train_seconds']}s; starting held-out comparison",flush=True)

        model.eval()
        model.gradient_checkpointing_disable()
        settings = dict(max_new_tokens=96,do_sample=True,temperature=0.8,top_p=0.9,top_k=40,
                        repetition_penalty=1.05,eos_token_id=eos,pad_token_id=eos,use_cache=True)
        result["generation"] = settings
        previous = {}
        for index,row in enumerate(dataset["test"]):
            for variant in ("A","B","C","D"):
                prior = previous.get(row["stream"]) if variant=="D" else None
                full_prompt = prompt(row,variant,prior)
                if variant=="D" and prior is None:
                    orig = result["generated"][-1]
                    assert orig["id"] == row["id"] and orig["variant"]=="C" and orig["prompt"]==full_prompt
                    result["generated"].append({**orig,"variant":"D","reused_from":"C"})
                    previous[row["stream"]] = orig["text"]
                    continue
                ids = [bos]+tokens(full_prompt)
                tensor = torch.tensor([ids],device=device)
                seed = SEED + index
                torch.manual_seed(seed)
                torch.cuda.manual_seed_all(seed)
                start = time.monotonic()
                with torch.inference_mode():
                    out = model.generate(input_ids=tensor,attention_mask=torch.ones_like(tensor),**settings)
                generated = out[0,len(ids):].tolist()
                ended = bool(generated and generated[-1]==eos)
                speech = tokenizer.decode(generated[:-1] if ended else generated,skip_special_tokens=False)
                result["generated"].append(dict(id=row["id"],variant=variant,prompt=full_prompt,prior=prior,text=speech,
                                                token_ids=generated,eos=ended,seconds=round(time.monotonic()-start,3),seed=seed))
                if variant=="D":
                    previous[row["stream"]] = speech
                print(f"{row['id']} {variant}: {len(generated)} tokens; EOS={ended}",flush=True)
                save("gpu_result.json",result)

        base_after = base_file.stat()
        assert (base_after.st_size,base_after.st_mtime_ns)==(base_before.st_size,base_before.st_mtime_ns)
        assert preflight["base_config_sha256"] == digest(BASE / "config.json")
        assert preflight["tokenizer_sha256"] == digest(BASE / "tokenizer.json")
        result["base_read_only_checks_passed"] = True
        assert len(result["generated"])==16
        result["status"] = "complete"
        save("gpu_result.json",result)
    except Exception:
        result.update(status="failed", error=traceback.format_exc())
        save("gpu_result.json",result)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train a fresh Gemma 4 LoRA for ordered Kioku memory realization")
    parser.add_argument("--run", type=Path, required=True, help="Directory containing dataset.json and preflight.json")
    parser.add_argument("--base", type=Path, required=True, help="Local unadapted model snapshot")
    options = parser.parse_args()
    RUN = options.run.resolve()
    BASE = options.base.resolve()
    main()
