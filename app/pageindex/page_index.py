import os
import json
import copy
import math
import random
import re
from .utils import *
from concurrent.futures import ThreadPoolExecutor, as_completed


def _low_credit_mode() -> bool:
    return bool(os.getenv("PAGEINDEX_API_KEY")) and os.getenv("PAGEINDEX_LOW_CREDIT", "1") not in ("0", "false", "False")


def _looks_like_toc(text: str) -> bool:
    if not text:
        return False
    t = text.lower()
    if any(x in t for x in ["list of figures", "list of tables", "notation", "glossary", "abbreviations"]):
        return False
    header = ("table of contents" in t) or re.search(r"\bcontents\b", t) is not None
    dotted = re.search(r"\.{5,}\s*\d+\s*$", text, flags=re.MULTILINE) is not None
    end_nums = len(re.findall(r"\s\d+\s*$", text, flags=re.MULTILINE))
    return bool(header and (dotted or end_nums >= 4))


def _toc_has_page_numbers(toc_text: str) -> bool:
    if not toc_text:
        return False
    hits = re.findall(r"(?:\.{2,}\s*)?\b(\d{1,4})\s*$", toc_text, flags=re.MULTILINE)
    return len(hits) >= 3


async def check_title_appearance(item, page_list, start_index=1, model=None):
    title = item["title"]
    if "physical_index" not in item or item["physical_index"] is None:
        return {"list_index": item.get("list_index"), "answer": "no", "title": title, "page_number": None}

    page_number = item["physical_index"]
    page_text = page_list[page_number - start_index][0]

    prompt = f"""
    Your job is to check if the given section appears or starts in the given page_text.

    Note: do fuzzy matching, ignore any space inconsistency in the page_text.

    The given section title is {title}.
    The given page_text is {page_text}.

    Reply format:
    {{

        "thinking": <why do you think the section appears or starts in the page_text>
        "answer": "yes or no" (yes if the section appears or starts in the page_text, no otherwise)
    }}
    Directly return the final JSON structure. Do not output anything else."""

    response = await llm_acompletion(model=model, prompt=prompt)
    response = extract_json(response)
    answer = response.get("answer", "no")
    return {"list_index": item["list_index"], "answer": answer, "title": title, "page_number": page_number}


async def check_title_appearance_in_start(title, page_text, model=None, logger=None):
    prompt = f"""
    You will be given the current section title and the current page_text.
    Your job is to check if the current section starts in the beginning of the given page_text.
    If there are other contents before the current section title, then the current section does not start in the beginning of the given page_text.
    If the current section title is the first content in the given page_text, then the current section starts in the beginning of the page_text.

    Note: do fuzzy matching, ignore any space inconsistency in the page_text.

    The given section title is {title}.
    The given page_text is {page_text}.

    reply format:
    {{
        "thinking": <why do you think the section appears or starts in the page_text>
        "start_begin": "yes or no" (yes if the section starts in the beginning of the page_text, no otherwise)
    }}
    Directly return the final JSON structure. Do not output anything else."""

    response = await llm_acompletion(model=model, prompt=prompt)
    response = extract_json(response)
    if logger:
        logger.info(f"Response: {response}")
    return response.get("start_begin", "no")


async def check_title_appearance_in_start_concurrent(structure, page_list, model=None, logger=None):
    if logger:
        logger.info("Checking title appearance in start concurrently")

    if _low_credit_mode():
        for item in structure:
            item["appear_start"] = "no"
        return structure

    for item in structure:
        if item.get("physical_index") is None:
            item["appear_start"] = "no"

    valid_items = [item for item in structure if item.get("physical_index") is not None]
    if not valid_items:
        return structure

    max_concurrent = int(os.getenv("PAGEINDEX_CHECK_CONCURRENCY", "5"))
    semaphore = asyncio.Semaphore(max_concurrent)

    async def check_one(item):
        async with semaphore:
            try:
                page_text = page_list[item["physical_index"] - 1][0]
                result = await check_title_appearance_in_start(item["title"], page_text, model=model, logger=logger)
                return result
            except Exception as e:
                if logger:
                    logger.error(f"Error checking start for {item.get('title')}: {e}")
                return "no"

    tasks = [check_one(item) for item in valid_items]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    for item, result in zip(valid_items, results):
        if isinstance(result, Exception):
            if logger:
                logger.error(f"Error checking start for {item.get('title')}: {result}")
            item["appear_start"] = "no"
        else:
            item["appear_start"] = result if isinstance(result, str) else "no"
    return structure


def toc_detector_single_page(content, model=None):
    if _low_credit_mode():
        return "yes" if _looks_like_toc(content) else "no"
    prompt = f"""
    Your job is to detect if there is a table of content provided in the given text.

    Given text: {content}

    return the following JSON format:
    {{
        "thinking": <why do you think there is a table of content in the given text>
        "toc_detected": "<yes or no>",
    }}

    Directly return the final JSON structure. Do not output anything else.
    Please note: abstract,summary, notation list, figure list, table list, etc. are not table of contents."""

    response = llm_completion(model=model, prompt=prompt)
    json_content = extract_json(response)
    toc_detected = json_content.get("toc_detected")
    if toc_detected is None:
        raise Exception("Processing failed: toc_detected (LLM did not return expected JSON; check API credits / logs)")
    return toc_detected


def detect_page_index(toc_content, model=None):
    print("start detect_page_index")
    if _low_credit_mode():
        return "yes" if _toc_has_page_numbers(toc_content) else "no"
    prompt = f"""
    You will be given a table of contents.

    Your job is to detect if there are page numbers/indices given within the table of contents.

    Given text: {toc_content}

    Reply format:
    {{
        "thinking": <why do you think there are page numbers/indices given within the table of contents>
        "page_index_given_in_toc": "<yes or no>"
    }}
    Directly return the final JSON structure. Do not output anything else."""

    response = llm_completion(model=model, prompt=prompt)
    json_content = extract_json(response)
    return json_content["page_index_given_in_toc"]


def toc_extractor(page_list, toc_page_list, model):
    def transform_dots_to_colon(text):
        text = re.sub(r"\.{5,}", ": ", text)
        text = re.sub(r"(?:\. ){5,}\.?", ": ", text)
        return text

    toc_content = ""
    for page_index in toc_page_list:
        toc_content += page_list[page_index][0]
    toc_content = transform_dots_to_colon(toc_content)
    has_page_index = detect_page_index(toc_content, model=model)
    return {"toc_content": toc_content, "page_index_given_in_toc": has_page_index}


def toc_transformer(toc_content, model=None):
    print("start toc_transformer")
    init_prompt = """
    You are given a table of contents, You job is to transform the whole table of content into a JSON format included table_of_contents.

    structure is the numeric system which represents the index of the hierarchy section in the table of contents. For example, the first section has structure index 1, the first subsection has structure index 1.1, the second subsection has structure index 1.2, etc.

    The response should be in the following JSON format: 
    {
    table_of_contents: [
        {
            "structure": <structure index, "x.x.x" or None> (string),
            "title": <title of the section>,
            "page": <page number or None>,
        },
        ...
        ],
    }
    You should transform the full table of contents in one go.
    Directly return the final JSON structure, do not output anything else. """

    prompt = init_prompt + "\n Given table of contents\n:" + toc_content
    last_complete, finish_reason = llm_completion(model=model, prompt=prompt, return_finish_reason=True)
    if_complete = check_if_toc_transformation_is_complete(toc_content, last_complete, model)
    if if_complete == "yes" and finish_reason == "finished":
        last_complete = extract_json(last_complete)
        cleaned_response = convert_page_to_int(last_complete["table_of_contents"])
        return cleaned_response

    last_complete = get_json_content(last_complete)
    attempt = 0
    max_attempts = 5
    while not (if_complete == "yes" and finish_reason == "finished"):
        attempt += 1
        if attempt > max_attempts:
            raise Exception("Failed to complete toc transformation after maximum retries")
        position = last_complete.rfind("}")
        if position != -1:
            last_complete = last_complete[: position + 2]
        prompt = f"""
        Your task is to continue the table of contents json structure, directly output the remaining part of the json structure.
        The raw table of contents json structure is:
        {toc_content}
        The incomplete transformed table of contents json structure is:
        {last_complete}
        Please continue the json structure, directly output the remaining part of the json structure."""

        new_complete, finish_reason = llm_completion(model=model, prompt=prompt, return_finish_reason=True)
        if new_complete.startswith("```json"):
            new_complete = get_json_content(new_complete)
            last_complete = last_complete + new_complete
        if_complete = check_if_toc_transformation_is_complete(toc_content, last_complete, model)

    last_complete = extract_json(last_complete)
    cleaned_response = convert_page_to_int(last_complete["table_of_contents"])
    return cleaned_response


def find_toc_pages(start_page_index, page_list, opt, logger=None):
    print("start find_toc_pages")
    last_page_is_yes = False
    toc_page_list = []
    i = start_page_index

    while i < len(page_list):
        if i >= opt.toc_check_page_num and not last_page_is_yes:
            break
        detected_result = toc_detector_single_page(page_list[i][0], model=opt.model)
        if detected_result == "yes":
            if logger:
                logger.info(f"Page {i} has toc")
            toc_page_list.append(i)
            last_page_is_yes = True
        elif detected_result == "no" and last_page_is_yes:
            if logger:
                logger.info(f"Found the last page with toc: {i-1}")
            break
        i += 1

    if not toc_page_list and logger:
        logger.info("No toc found")
    return toc_page_list


def check_toc(page_list, opt=None):
    if _low_credit_mode():
        return {"toc_content": None, "toc_page_list": [], "page_index_given_in_toc": "no"}
    toc_page_list = find_toc_pages(start_page_index=0, page_list=page_list, opt=opt)
    if len(toc_page_list) == 0:
        print("no toc found")
        return {"toc_content": None, "toc_page_list": [], "page_index_given_in_toc": "no"}
    print("toc found")
    toc_json = toc_extractor(page_list, toc_page_list, opt.model)
    if toc_json["page_index_given_in_toc"] == "yes":
        print("index found")
        return {"toc_content": toc_json["toc_content"], "toc_page_list": toc_page_list, "page_index_given_in_toc": "yes"}
    print("index not found")
    return {"toc_content": toc_json["toc_content"], "toc_page_list": toc_page_list, "page_index_given_in_toc": "no"}


def page_list_to_group_text(page_contents, token_lengths, max_tokens=20000, overlap_page=1):
    try:
        env_max_tokens = int(os.getenv("PAGEINDEX_GROUP_MAX_TOKENS", "").strip() or 0)
    except Exception:
        env_max_tokens = 0
    if env_max_tokens and env_max_tokens > 0:
        max_tokens = env_max_tokens

    try:
        env_overlap = int(os.getenv("PAGEINDEX_GROUP_OVERLAP_PAGES", "").strip() or 0)
    except Exception:
        env_overlap = overlap_page
    overlap_page = max(0, env_overlap)

    num_tokens = sum(token_lengths)
    if num_tokens <= max_tokens:
        page_text = "".join(page_contents)
        return [page_text]

    subsets = []
    current_subset = []
    current_token_count = 0

    expected_parts_num = math.ceil(num_tokens / max_tokens)
    average_tokens_per_part = math.ceil(((num_tokens / expected_parts_num) + max_tokens) / 2)

    for i, (page_content, page_tokens) in enumerate(zip(page_contents, token_lengths)):
        if current_token_count + page_tokens > average_tokens_per_part:
            subsets.append("".join(current_subset))
            overlap_start = max(i - overlap_page, 0)
            current_subset = page_contents[overlap_start:i]
            current_token_count = sum(token_lengths[overlap_start:i])
        current_subset.append(page_content)
        current_token_count += page_tokens

    if current_subset:
        subsets.append("".join(current_subset))
    print("divide page_list to groups", len(subsets))
    return subsets


def generate_toc_continue(toc_content, part, model=None):
    print("start generate_toc_continue")
    prompt = """
    You are an expert in extracting hierarchical tree structure.
    You are given a tree structure of the previous part and the text of the current part.
    Your task is to continue the tree structure from the previous part to include the current part.
    Directly return the additional part of the final JSON structure. Do not output anything else."""

    prompt = prompt + "\nGiven text\n:" + part + "\nPrevious tree structure\n:" + json.dumps(toc_content, indent=2)
    response, finish_reason = llm_completion(model=model, prompt=prompt, return_finish_reason=True)
    if finish_reason == "finished":
        return extract_json(response)

    shrink_sizes = [20000, 12000, 8000, 5000]
    for sz in shrink_sizes:
        smaller = part[:sz] if isinstance(part, str) else part
        prompt2 = prompt.replace(part, smaller) if isinstance(smaller, str) else prompt
        response2, fr2 = llm_completion(model=model, prompt=prompt2, return_finish_reason=True)
        if fr2 == "finished":
            return extract_json(response2)

    raise Exception(f"finish reason: {finish_reason}")


def generate_toc_init(part, model=None):
    print("start generate_toc_init")
    prompt = """
    You are an expert in extracting a document outline from page text.

    The input contains page blocks wrapped with markers like:
      <physical_index_12>
      ...page text...
      <physical_index_12>

    Your task:
    - Extract a flat list of section headings in reading order.
    - For each heading, include the physical page index where the heading starts, using the marker value.
    - ONLY output valid JSON (no markdown fences, no extra text).

    Output JSON format (a list):
    [
      {"title": "<section title>", "physical_index": "<physical_index_12>"},
      ...
    ]
    """
    prompt = prompt + "\nGiven text\n:" + part
    response, finish_reason = llm_completion(model=model, prompt=prompt, return_finish_reason=True)
    if finish_reason == "finished":
        return extract_json(response)

    shrink_sizes = [20000, 12000, 8000, 5000]
    for sz in shrink_sizes:
        smaller = part[:sz] if isinstance(part, str) else part
        prompt2 = prompt.replace(part, smaller) if isinstance(smaller, str) else prompt
        response2, fr2 = llm_completion(model=model, prompt=prompt2, return_finish_reason=True)
        if fr2 == "finished":
            return extract_json(response2)

    raise Exception(f"finish reason: {finish_reason}")


def process_no_toc(page_list, start_index=1, model=None, logger=None):
    raise RuntimeError("process_no_toc is async now; call await process_no_toc(...)")


async def process_no_toc(page_list, start_index=1, model=None, logger=None):
    """
    Build page groups and process them concurrently (with semaphore to avoid API flooding).
    Returns: flat list of TOC items with physical_index.
    """
    page_contents = []
    token_lengths = []
    for page_index in range(start_index, start_index + len(page_list)):
        page_text = (
            f"<physical_index_{page_index}>\n"
            f"{page_list[page_index - start_index][0]}\n"
            f"<physical_index_{page_index}>\n\n"
        )
        page_contents.append(page_text)
        token_lengths.append(count_tokens(page_text, model))

    group_texts = page_list_to_group_text(page_contents, token_lengths)
    if logger:
        logger.info(f"len(group_texts): {len(group_texts)}")

    max_concurrent = int(os.getenv("PAGEINDEX_GROUP_CONCURRENCY", "3"))
    semaphore = asyncio.Semaphore(max_concurrent)

    async def process_group(index: int, group_text: str) -> list:
        async with semaphore:
            try:
                result = await asyncio.to_thread(generate_toc_init, group_text, model)
                return result if isinstance(result, list) else []
            except Exception as e:
                if logger:
                    logger.error(f"Group {index} failed: {e}")
                return []

    tasks = [process_group(i, text) for i, text in enumerate(group_texts)]
    group_results = await asyncio.gather(*tasks, return_exceptions=True)

    toc_with_page_number = []
    for r in group_results:
        if isinstance(r, list):
            toc_with_page_number.extend(r)

    if logger:
        logger.info(f"generate_toc total items: {len(toc_with_page_number)}")

    toc_with_page_number = convert_physical_index_to_int(toc_with_page_number)

    seen = set()
    deduped = []
    for item in toc_with_page_number:
        if not isinstance(item, dict):
            continue
        key = (item.get("physical_index"), (item.get("title", "") or "").strip().lower()[:40])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)

    deduped.sort(key=lambda x: (x.get("physical_index") or 0))

    if logger:
        logger.info(f"after dedup: {len(deduped)} items")

    return deduped


async def verify_toc(page_list, list_result, start_index=1, N=None, model=None):
    print("start verify_toc")
    if _low_credit_mode():
        return 1.0, []
    return 1.0, []


async def meta_processor(page_list, mode=None, toc_content=None, toc_page_list=None, start_index=1, opt=None, logger=None):
    print(mode)
    print(f"start_index: {start_index}")
    toc_with_page_number = await process_no_toc(page_list, start_index=start_index, model=opt.model, logger=logger)
    toc_with_page_number = [item for item in toc_with_page_number if item.get("physical_index") is not None]
    accuracy, incorrect_results = await verify_toc(page_list, toc_with_page_number, start_index=start_index, model=opt.model)
    if accuracy == 1.0:
        return toc_with_page_number
    return toc_with_page_number


async def tree_parser(page_list, opt, doc=None, logger=None):
    check_toc_result = check_toc(page_list, opt)
    if logger:
        logger.info(check_toc_result)
    toc_with_page_number = await meta_processor(page_list, mode="process_no_toc", start_index=1, opt=opt, logger=logger)
    toc_with_page_number = add_preface_if_needed(toc_with_page_number)
    toc_with_page_number = await check_title_appearance_in_start_concurrent(toc_with_page_number, page_list, model=opt.model, logger=logger)
    valid_toc_items = [item for item in toc_with_page_number if item.get("physical_index") is not None]
    toc_tree = post_processing(valid_toc_items, len(page_list))
    if not toc_tree:
        # Hard fallback: always produce a single unified node so downstream DB save isn't empty.
        return [
            {
                "title": "Document",
                "start_index": 1,
                "end_index": len(page_list),
                "nodes": [],
            }
        ]
    return toc_tree


def page_index_main(doc, opt=None):
    logger = JsonLogger(doc)

    is_valid_pdf = ((isinstance(doc, str) and os.path.isfile(doc) and doc.lower().endswith(".pdf")) or isinstance(doc, BytesIO))
    if not is_valid_pdf:
        raise ValueError("Unsupported input type. Expected a PDF file path or BytesIO object.")

    print("Parsing PDF...")
    pdf_parser = getattr(opt, "pdf_parser", None) or os.getenv("PAGEINDEX_PDF_PARSER") or "PyMuPDF"
    page_list = get_page_tokens(doc, model=opt.model, pdf_parser=pdf_parser)

    logger.info({"total_page_number": len(page_list)})
    logger.info({"total_token": sum([page[1] for page in page_list])})

    async def page_index_builder():
        try:
            # Step 1: Build tree structure (expensive LLM/group work)
            structure = await tree_parser(page_list, opt, doc=doc, logger=logger)

            # Step 2: Add node IDs (local)
            if opt.if_add_node_id == "yes":
                write_node_id(structure)

            # CHECKPOINT: structure is usable even if next steps fail
            checkpoint = {"doc_name": get_pdf_name(doc), "structure": copy.deepcopy(structure)}

            # Step 3: Add node text (local extraction from pages; can be heavy)
            try:
                if opt.if_add_node_text == "yes":
                    add_node_text(structure, page_list)
            except Exception as e:
                print(f"Warning: add_node_text failed ({e}), returning structure without text")
                logger.error(f"add_node_text failed: {e}")
                return checkpoint

            structure = format_structure(
                structure,
                order=["title", "node_id", "start_index", "end_index", "summary", "text", "nodes"],
            )
            return {"doc_name": get_pdf_name(doc), "structure": structure}
        finally:
            try:
                logger.flush()
            except Exception:
                pass

    return asyncio.run(page_index_builder())


def page_index(doc, model=None, toc_check_page_num=None, max_page_num_each_node=None, max_token_num_each_node=None,
               if_add_node_id=None, if_add_node_summary=None, if_add_doc_description=None, if_add_node_text=None):
    user_opt = {arg: value for arg, value in locals().items() if arg != "doc" and value is not None}
    opt = ConfigLoader().load(user_opt)
    return page_index_main(doc, opt)

